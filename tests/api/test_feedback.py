"""/metrics, /feedback and live accuracy. The tests marked needs_db want a real Postgres in TEST_DATABASE_URL."""
import math
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from test_app import AI, HUMAN, FakeModel

from captionguard.api import app as api
from captionguard.api.store import PredictionStore

URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


def make_client(monkeypatch, url):
    monkeypatch.setattr(api, "load_model", lambda: None)
    # a new version per test, so old rows in the database do not count
    monkeypatch.setattr(api, "state", {"model": FakeModel(), "model_version": uuid.uuid4().hex, "error": None})
    monkeypatch.setattr(api, "store", PredictionStore(url) if url else None)
    return TestClient(api.app)


def metric(name, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0


def accuracy(client) -> float:
    client.get("/metrics")
    return REGISTRY.get_sample_value("captionguard_live_accuracy")


def send_labelled(client, texts, true_label):
    for r in client.post("/predict/batch", json={"texts": texts}).json():
        body = {"request_id": r["request_id"], "true_label": true_label}
        assert client.post("/feedback", json=body).status_code == 204


def test_metrics_count_requests_and_labels(monkeypatch):
    def snapshot():
        return [metric("captionguard_requests_total", endpoint="/predict", status="200"),
                metric("captionguard_requests_total", endpoint="/predict", status="422"),
                metric("captionguard_predictions_total", label="ai")]

    with make_client(monkeypatch, None) as client:
        before = snapshot()
        client.post("/predict", json={"text": AI})
        client.post("/predict", json={"text": "too short"})
        assert [a - b for a, b in zip(snapshot(), before, strict=True)] == [1, 1, 1]
        text = client.get("/metrics").text
        assert "captionguard_request_latency_seconds_bucket" in text
        assert 'endpoint="/metrics"' not in text


@pytest.mark.parametrize("url", [None, "postgresql://nobody@127.0.0.1:1/none"])
def test_predict_works_without_database(monkeypatch, url):
    with make_client(monkeypatch, url) as client:
        r = client.post("/predict", json={"text": AI})
        assert r.status_code == 200
        body = {"request_id": r.json()["request_id"], "true_label": "ai"}
        assert client.post("/feedback", json=body).status_code == 503
        assert math.isnan(accuracy(client))


def test_bad_true_label_is_422(monkeypatch):
    with make_client(monkeypatch, None) as client:
        body = {"request_id": str(uuid.uuid4()), "true_label": "robot"}
        assert client.post("/feedback", json=body).status_code == 422


@needs_db
def test_live_accuracy_window(monkeypatch):
    with make_client(monkeypatch, URL) as client:
        api.store.pool.wait()
        send_labelled(client, [AI] * 49, "ai")
        assert math.isnan(accuracy(client))          # fewer than 50 labels: unknown
        send_labelled(client, [AI], "human")
        assert accuracy(client) == pytest.approx(49 / 50)
        send_labelled(client, [HUMAN] * 200, "ai")   # now the last 200 are all wrong
        assert accuracy(client) == 0


@needs_db
def test_unknown_request_id_is_404(monkeypatch):
    with make_client(monkeypatch, URL) as client:
        api.store.pool.wait()
        body = {"request_id": str(uuid.uuid4()), "true_label": "ai"}
        assert client.post("/feedback", json=body).status_code == 404
