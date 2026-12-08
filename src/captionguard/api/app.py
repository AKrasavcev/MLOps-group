"""CaptionGuard API (AGENTS.md §7). Run by docker/Dockerfile.api as `captionguard.api.app:app`.

The model is loaded once, at startup, from $MODEL_URI (a registry alias on the cluster, a folder locally).
If loading fails the app stays up and /health answers 503, so the k8s probes keep the pod out of the Service.
Input texts are never logged, only their length.
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from captionguard.api.schemas import BatchRequest, Prediction, PredictRequest
from captionguard.text import MIN_WORDS, count_words

log = logging.getLogger("captionguard.api")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

MODEL_URI = os.getenv("MODEL_URI", "models:/captionguard@champion")
state: dict = {"model": None, "model_version": None, "error": None}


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
        log.info("model loaded: %s (version %s)", MODEL_URI, version)
    except Exception as e:
        state["error"] = f"{type(e).__name__}: {e}"
        log.exception("model load failed: %s", MODEL_URI)


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_model()
    yield


app = FastAPI(title="CaptionGuard", lifespan=lifespan)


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
        log.info("request_id=%s n_words=%d label=%s model_ms=%.1f", r.request_id, n, r.label, ms)
    return results


# Plain `def`: FastAPI runs these in a thread pool, so the CPU-bound model does not block /health.
@app.post("/predict")
def predict(body: PredictRequest) -> Prediction:
    return classify([body.text])[0]


@app.post("/predict/batch")
def predict_batch(body: BatchRequest) -> list[Prediction]:
    """All or nothing: one text that is too short rejects the whole batch."""
    return classify(body.texts)


@app.get("/health")
def health():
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
