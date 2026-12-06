"""DRAFT, a placeholder made by T2.4 (API image + k8s) so the image runs. T3.1 replaces it.

What the image and the k8s manifests (k8s/api/) expect from this module. Keep these when you replace it:
- `captionguard.api.app:app` is an ASGI app. The image runs it with uvicorn on $PORT (8000).
- `GET /health` returns 200 only when the model is loaded, and 503 otherwise. The startup, readiness and liveness
  probes all use it. The body includes `model_version` and `image` (AGENTS.md §7).
- The model is loaded once at startup from $MODEL_URI (default `models:/captionguard@champion`). The MLflow login
  comes from the `mlflow-client` Secret (MLFLOW_TRACKING_URI/USERNAME/PASSWORD).
- Only /tmp is writable. The root FS is read-only.
- Env from the Deployment: MODEL_URI, IMAGE (full image ref), GIT_COMMIT (baked into the image), LOG_LEVEL,
  DATABASE_URL (prediction store, from the `captionguard-db` Secret).

TODO T3.1: /predict, /predict/batch, the 422 insufficient_text rule (captionguard.text.MIN_WORDS), request_id,
           tests with a fake model.
TODO T3.2: /metrics (names from docs/contracts.md), the prediction store (DATABASE_URL), /feedback.
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

log = logging.getLogger("captionguard.api")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

MODEL_URI = os.getenv("MODEL_URI", "models:/captionguard@champion")
state: dict = {"model": None, "model_version": None, "error": None}


def resolve_version(uri: str) -> str | None:
    """models:/<name>@<alias> -> registry version number, so /health shows which version is pinned."""
    if not (uri.startswith("models:/") and "@" in uri):
        return None
    from mlflow import MlflowClient

    name, alias = uri.removeprefix("models:/").split("@", 1)
    return MlflowClient().get_model_version_by_alias(name, alias).version


def load_model() -> None:
    import mlflow.pyfunc

    try:
        version = resolve_version(MODEL_URI)
        # Load the resolved version, not the alias, so a later alias move cannot change what this pod serves.
        uri = f"models:/{MODEL_URI.removeprefix('models:/').split('@', 1)[0]}/{version}" if version else MODEL_URI
        state["model"] = mlflow.pyfunc.load_model(uri)
        state["model_version"] = version
        log.info("model loaded: %s (version %s)", MODEL_URI, version)
    except Exception as e:  # degraded: stay up, /health says 503, probes keep the pod out of the Service
        state["error"] = f"{type(e).__name__}: {e}"
        log.exception("model load failed: %s", MODEL_URI)


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_model()
    yield


app = FastAPI(title="CaptionGuard", lifespan=lifespan)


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
