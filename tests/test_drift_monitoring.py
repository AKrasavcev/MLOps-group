"""Replay scenarios and drift features. Evidently itself runs only in the drift image environment."""
import pandas as pd
import pytest

from captionguard.monitoring import replay
from captionguard.monitoring.features import REFERENCE, describe, features


def test_describe():
    d = describe("The band plays, the crowd sings. The night ends.")
    assert d["n_words"] == 9
    assert d["sentence_length"] == 4.5
    assert d["comma_rate"] == pytest.approx(1 / 9)
    assert d["unique_words"] == pytest.approx(7 / 9)
    assert d["stopword_rate"] == pytest.approx(3 / 9)


def test_reference_matches_the_features():
    reference = pd.read_csv(REFERENCE)
    assert list(reference.columns) == list(features(["some text"]).columns)
    assert len(reference) == 2000


def test_replay_keeps_labels_balanced(tmp_path, monkeypatch):
    normal = pd.DataFrame({"text": [f"normal {i}" for i in range(40)], "label": [0, 1] * 20})
    normal.to_parquet(tmp_path / "s1_lpmc_test.parquet")
    pd.DataFrame({"text": [f"new {i}" for i in range(8)], "label": 0}).to_parquet(tmp_path / "s4_sdd_test.parquet")
    monkeypatch.setattr(replay, "DRIFT_DIR", tmp_path)
    texts = replay.build("s4", n=20)                       # only 8 new texts exist, so 8 + 8
    assert texts["label"].value_counts().to_dict() == {0: 8, 1: 8}
    assert texts[texts["label"] == 0]["text"].str.startswith("new").all()
    assert replay.build("s1", n=20)["label"].value_counts().to_dict() == {0: 10, 1: 10}
