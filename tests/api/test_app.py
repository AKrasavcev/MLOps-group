"""API tests with a fake model: no MLflow, no database, no cluster."""
import logging

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from captionguard.api import app as api

HUMAN = "word " * 15
AI = "robot " * 15


class FakeModel:
    def predict(self, df):
        is_ai = df["text"].str.contains("robot")
        return pd.DataFrame({"p_ai": is_ai.map({True: 0.9, False: 0.1}),
                             "label": is_ai.map({True: "ai", False: "human"})})


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "load_model", lambda: None)
    monkeypatch.setattr(api, "state", {"model": FakeModel(), "model_version": "7", "error": None})
    with TestClient(api.app) as c:
        yield c


def test_predict(client):
    r = client.post("/predict", json={"text": AI})
    assert r.status_code == 200
    body = r.json()
    assert body.pop("request_id")
    assert body == {"label": "ai", "p_ai": 0.9, "model_version": "7"}


def test_14_words_is_rejected(client):
    r = client.post("/predict", json={"text": "word " * 14})
    assert (r.status_code, r.json()) == (422, {"error": "insufficient_text"})


def test_batch_keeps_order_and_ids_are_unique(client):
    r = client.post("/predict/batch", json={"texts": [AI, HUMAN, AI]})
    assert [x["label"] for x in r.json()] == ["ai", "human", "ai"]
    assert len({x["request_id"] for x in r.json()}) == 3


@pytest.mark.parametrize("texts", [[], [HUMAN] * 257, [HUMAN, "too short"]])
def test_bad_batch_is_rejected(client, texts):
    assert client.post("/predict/batch", json={"texts": texts}).status_code == 422


def test_no_model_means_503(client):
    api.state["model"] = None
    assert client.get("/health").status_code == 503
    assert client.post("/predict", json={"text": HUMAN}).status_code == 503


def test_health_shows_version(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["model_version"] == "7"


def test_text_is_not_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        client.post("/predict", json={"text": AI})
    assert "n_words=15" in caplog.text
    assert "robot" not in caplog.text
