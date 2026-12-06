"""MLflow setup. MLFLOW_TRACKING_URI (+ USERNAME/PASSWORD) from the shell selects the team server;
without it runs go to a local sqlite file (drafts only, PLAN §2.7)."""
from __future__ import annotations

import os

import mlflow

from captionguard.config import ROOT

LOCAL_URI = f"sqlite:///{ROOT / 'mlflow.db'}"


def setup(experiment: str) -> str:
    uri = os.getenv("MLFLOW_TRACKING_URI") or LOCAL_URI
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(experiment)
    return uri
