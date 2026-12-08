"""CaptionGuard API. Run by docker/Dockerfile.api as `captionguard.api.app:app`.

The model is loaded once, at startup, from $MODEL_URI (a registry alias on the cluster, a folder locally).
If loading fails the app stays up and /health answers 503, so the k8s probes keep the pod out of the Service.
Predictions are stored in Postgres ($DATABASE_URL). Input texts are never logged, only their length.
"""
from __future__ import annotations

import logging
import math
import os
import time
import uuid
from contextlib import asynccontextmanager

import pandas as pd
import psycopg
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from captionguard.api import metrics
from captionguard.api.schemas import BatchRequest, FeedbackRequest, Prediction, PredictRequest
from captionguard.api.store import PredictionStore
from captionguard.api.writer import PredictionWriter
from captionguard.text import MIN_WORDS, count_words

log = logging.getLogger("captionguard.api")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

MODEL_URI = os.getenv("MODEL_URI", "models:/captionguard@champion")
state: dict = {"model": None, "model_version": None, "error": None}
# None without DATABASE_URL (plain `make serve-local`): predictions work, /feedback answers 503.
store = PredictionStore(os.environ["DATABASE_URL"]) if os.getenv("DATABASE_URL") else None
writer: PredictionWriter | None = None   # started with the app when there is a store


class InsufficientText(Exception):
    """A text has fewer than MIN_WORDS words."""


def resolve_model(uri: str) -> tuple[str, str]:
    """(uri to load, version). An alias is pinned to its current version, so moving it later
    cannot change what this pod serves."""
    if not uri.startswith("models:/"):
        return uri, "local"
    if "@" not in uri:
        return uri, uri.rsplit("/", 1)[1]
    from mlflow import MlflowClient

    name, alias = uri.removeprefix("models:/").split("@", 1)
    version = str(MlflowClient().get_model_version_by_alias(name, alias).version)
    return f"models:/{name}/{version}", version


def load_model() -> None:
    import mlflow.pyfunc

    try:
        uri, version = resolve_model(MODEL_URI)
        state.update(model=mlflow.pyfunc.load_model(uri), model_version=version, error=None)
        metrics.MODEL_INFO.labels(version, os.getenv("IMAGE", "unknown")).set(1)
        log.info("model loaded: %s (version %s)", MODEL_URI, version)
    except Exception as e:
        state["error"] = f"{type(e).__name__}: {e}"
        log.exception("model load failed: %s", MODEL_URI)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global writer
    load_model()
    if store:
        store.open()
        writer = PredictionWriter(store)
    yield
    if store:
        writer.stop()
        writer = None
        store.close()


app = FastAPI(title="CaptionGuard", lifespan=lifespan)
app.middleware("http")(metrics.measure)


@app.exception_handler(InsufficientText)
async def insufficient_text(_, __):
    return JSONResponse({"error": "insufficient_text"}, status_code=422)


def classify(texts: list[str]) -> list[Prediction]:
    if state["model"] is None:
        raise HTTPException(503, "model not loaded")
    n_words = [count_words(t) for t in texts]
    if min(n_words) < MIN_WORDS:
        raise InsufficientText
    start = time.perf_counter()
    out = state["model"].predict(pd.DataFrame({"text": texts}))
    ms = (time.perf_counter() - start) * 1000
    results = [
        Prediction(label=label, p_ai=p_ai, model_version=state["model_version"], request_id=str(uuid.uuid4()))
        for label, p_ai in zip(out["label"], out["p_ai"], strict=True)
    ]
    for r, n in zip(results, n_words, strict=True):
        metrics.PREDICTIONS.labels(r.label).inc()
        metrics.P_AI.observe(r.p_ai)
        metrics.INPUT_WORDS.observe(n)
        log.info("request_id=%s n_words=%d label=%s model_ms=%.1f", r.request_id, n, r.label, ms)
    if writer:
        writer.add([(r.request_id, t, n, r.p_ai, r.label, r.model_version)
                    for r, t, n in zip(results, texts, n_words, strict=True)])
    return results


def from_store(read) -> float:
    """A number from the prediction store for /metrics. NaN = unknown: it never matches an alert rule,
    while 0 would fire LowLiveAccuracy."""
    if store is None:
        return math.nan
    try:
        value = read(store)
    except psycopg.Error:
        return math.nan
    return math.nan if value is None else value


# Plain `def`: FastAPI runs these in a thread pool, so the model and the database do not block /health.
@app.post("/predict")
def predict(body: PredictRequest) -> Prediction:
    return classify([body.text])[0]


@app.post("/predict/batch")
def predict_batch(body: BatchRequest) -> list[Prediction]:
    """All or nothing: one text that is too short rejects the whole batch."""
    return classify(body.texts)


@app.post("/feedback", status_code=204)
def feedback(body: FeedbackRequest) -> None:
    if store is None:
        raise HTTPException(503, "no prediction store")
    try:
        # The prediction may still be in the queue of the pod that made it (writer.py): retry for up to 1 s.
        for wait in (0, 0.02, 0.08, 0.3, 0.6):
            time.sleep(wait)
            found = store.add_feedback(body.request_id, body.true_label)
            if found:
                break
    except psycopg.Error as e:
        raise HTTPException(503, "prediction store unavailable") from e
    if not found:
        raise HTTPException(404, "unknown request_id")


@app.get("/metrics")
def prometheus_metrics() -> Response:
    metrics.LIVE_ACCURACY.set(from_store(lambda s: s.live_accuracy(state["model_version"])))
    metrics.DRIFT_SHARE.set(from_store(lambda s: s.drift_share()))
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# `async`: still answers when every pool thread is busy, so k8s does not restart a pod that is only under load.
@app.get("/health")
async def health():
    ok = state["model"] is not None
    body = {
        "status": "ok" if ok else "degraded",
        "model_loaded": ok,
        "model_uri": MODEL_URI,
        "model_version": state["model_version"],
        "image": os.getenv("IMAGE", "unknown"),
        "git_commit": os.getenv("GIT_COMMIT", "unknown"),
    }
    if not ok:
        body["error"] = state["error"]
    return JSONResponse(body, status_code=200 if ok else 503)
