"""Locust load test for the CaptionGuard API (T2.9, NFR-03 latency, NFR-05 HPA scale-out).

Every simulated user sends one `POST /predict` per second (`constant_throughput(1)`), so users = RPS.
The load shape (below) ramps to LT_RPS users over LT_RAMP s, holds them for LT_HOLD s, then stops.
Normally started by loadtest/run.sh (`make loadtest`), which runs it twice: 50 RPS (NFR-03) and a
higher rate that should make the HPA scale out (NFR-05).

    locust -f loadtest/locustfile.py --headless -H http://localhost:8000      # LT_* env vars below

Env:
    LT_RPS   target requests per second (default 50)
    LT_RAMP  seconds to reach LT_RPS (default 20)
    LT_HOLD  seconds to hold LT_RPS (default 120)
    LT_PATH  /predict (default). /health = dry run of the tooling while the API has no /predict yet.

Captions come from data/processed/test.parquet (after `dvc pull`), otherwise from the committed fixture,
so every text passes the >= 15 words rule and the 422 path is not what we measure.
"""
from __future__ import annotations

import os
import random
from pathlib import Path

import pandas as pd
from locust import HttpUser, LoadTestShape, constant_throughput, task

ROOT = Path(__file__).resolve().parents[1]
RPS = int(os.getenv("LT_RPS", "50"))
RAMP = int(os.getenv("LT_RAMP", "20"))
HOLD = int(os.getenv("LT_HOLD", "120"))
PATH = os.getenv("LT_PATH", "/predict")


def load_texts() -> list[str]:
    processed = ROOT / "data/processed/test.parquet"          # contract format, after `dvc pull`
    if processed.exists():
        return pd.read_parquet(processed, columns=["text"])["text"].tolist()
    # Raw LP-MC fixture: human (ground truth) + AI captions; never caption_attribute_prediction.
    cols = ["caption_ground_truth", "caption_writing", "caption_summary", "caption_paraphrase"]
    raw = pd.read_parquet(ROOT / "tests/data/fixtures/lpmc/test.parquet", columns=cols)
    texts = raw.melt()["value"].dropna()
    return [t for t in texts if len(t.split()) >= 20]   # margin over the 15-word rule, so no 422s


TEXTS = load_texts()


class ApiUser(HttpUser):
    wait_time = constant_throughput(1)

    def on_start(self):
        # kube-proxy balances per TCP connection. With keep-alive, users opened before the HPA adds pods
        # would never reach the new pods, so every request opens its own connection (like many real clients).
        self.client.headers["Connection"] = "close"

    @task
    def predict(self):
        if PATH == "/health":
            self.client.get("/health")
            return
        with self.client.post("/predict", json={"text": random.choice(TEXTS)}, catch_response=True) as r:
            if r.status_code == 200 and "p_ai" not in r.json():
                r.failure("200 without p_ai")


class RampHold(LoadTestShape):
    def tick(self):
        t = self.get_run_time()
        if t < RAMP:
            return max(1, round(RPS * t / RAMP)), max(1, RPS / RAMP)
        if t < RAMP + HOLD:
            return RPS, max(1, RPS / RAMP)
        return None
