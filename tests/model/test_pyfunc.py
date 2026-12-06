"""pyfunc contract (docs/contracts.md): DataFrame[text] -> DataFrame[p_ai, label]; survives save/load."""
import mlflow.pyfunc
import pandas as pd
import pytest
from mlflow.models import infer_signature

from captionguard.models.baseline import make_baseline
from captionguard.models.pyfunc import CaptionGuardModel
from captionguard.models.tfidf import make_tfidf
from captionguard.train import INPUT_EXAMPLE, save_pyfunc

TFIDF = {"char_ngram_range": [2, 4], "word_ngram_range": [1, 1], "min_df": 1, "max_features": 5000, "C": 1.0}


@pytest.fixture(scope="module")
def model(processed_fixture):
    train = processed_fixture["train"]
    return CaptionGuardModel(make_tfidf(TFIDF, 0).fit(train["text"], train["label"]), 0.5, "tfidf")


def test_output_schema(model, processed_fixture):
    out = model.predict(None, processed_fixture["test"][["text"]])
    assert list(out.columns) == ["p_ai", "label"]
    assert out["p_ai"].between(0, 1).all()
    assert set(out["label"]) <= {"human", "ai"}
    assert ((out["p_ai"] >= 0.5) == (out["label"] == "ai")).all()


def test_accepts_list_and_str(model):
    text = INPUT_EXAMPLE["text"].iloc[0]
    assert len(model.predict(None, [text, text])) == 2
    assert len(model.predict(None, text)) == 1


def test_learns_something_on_fixture(model, processed_fixture):
    test = processed_fixture["test"]
    out = model.predict(None, test[["text"]])
    assert ((out["label"] == "ai").astype(int) == test["label"]).mean() > 0.7


@pytest.mark.parametrize("kind", ["tfidf", "baseline"])
def test_save_load_roundtrip(tmp_path, processed_fixture, kind, model):
    train = processed_fixture["train"]
    if kind == "baseline":
        model = CaptionGuardModel(make_baseline(0).fit(train["text"], train["label"]), 0.5, "baseline")
    signature = infer_signature(INPUT_EXAMPLE, model.predict(None, INPUT_EXAMPLE))
    save_pyfunc(model, tmp_path / kind, signature)
    loaded = mlflow.pyfunc.load_model(str(tmp_path / kind))
    batch = pd.DataFrame({"text": processed_fixture["test"]["text"].head(5)})
    pd.testing.assert_frame_equal(loaded.predict(batch), model.predict(None, batch))
    assert loaded.unwrap_python_model().threshold == 0.5
