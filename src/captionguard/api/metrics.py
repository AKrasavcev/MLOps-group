"""Prometheus metrics of the API, served on GET /metrics."""
from __future__ import annotations

import time

from prometheus_client import Counter, Gauge, Histogram

# Only these are measured. /health probes and /metrics scrapes would hide the real latency.
TRACKED = {"/predict", "/predict/batch", "/feedback"}

REQUESTS = Counter("captionguard_requests_total", "Requests by endpoint and HTTP status", ["endpoint", "status"])
LATENCY = Histogram("captionguard_request_latency_seconds", "Request latency", ["endpoint"],
                    buckets=(.005, .01, .025, .05, .075, .1, .15, .2, .3, .5, 1, 2.5, 5))
PREDICTIONS = Counter("captionguard_predictions_total", "Predictions by label", ["label"])
P_AI = Histogram("captionguard_p_ai", "Predicted probability of ai", buckets=[i / 10 for i in range(1, 11)])
INPUT_WORDS = Histogram("captionguard_input_words", "Words per input text",
                        buckets=(20, 30, 40, 50, 75, 100, 150, 200, 300))
MODEL_INFO = Gauge("captionguard_model_info", "Always 1; the labels say what this pod serves", ["version", "image"])
LIVE_ACCURACY = Gauge("captionguard_live_accuracy", "Accuracy on the last 200 labelled predictions; NaN = unknown")
DRIFT_SHARE = Gauge("captionguard_drift_share", "Share of drifted features in the latest drift check; NaN = unknown")
STORE_ERRORS = Counter("captionguard_store_errors_total", "Requests whose predictions could not be stored")


async def measure(request, call_next):
    """HTTP middleware: count and time every request to a TRACKED path."""
    path = request.url.path
    if path not in TRACKED:
        return await call_next(request)
    start, status = time.perf_counter(), 500   # 500 stays if the handler crashes
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        REQUESTS.labels(path, str(status)).inc()
        LATENCY.labels(path).observe(time.perf_counter() - start)
