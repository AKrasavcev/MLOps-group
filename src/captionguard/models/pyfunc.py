"""Model-agnostic MLflow pyfunc (PLAN §2.1, docs/contracts.md).

Input: DataFrame with a `text` column. Output: DataFrame with `p_ai` (float, P(ai)) and `label`
("human" / "ai"). The decision threshold lives inside the model, so the API never needs to know which
model family it serves, and the alias rollback works across families.
"""
from __future__ import annotations

import mlflow.pyfunc
import pandas as pd

LABELS = {0: "human", 1: "ai"}


class CaptionGuardModel(mlflow.pyfunc.PythonModel):
    def __init__(self, pipeline, threshold: float, model_type: str):
        self.pipeline = pipeline
        self.threshold = float(threshold)
        self.model_type = model_type

    def p_ai(self, texts) -> pd.Series:
        return pd.Series(self.pipeline.predict_proba(list(texts))[:, 1], dtype="float64")

    def predict(self, context, model_input, params=None) -> pd.DataFrame:
        if isinstance(model_input, pd.DataFrame):
            texts = model_input["text"].astype(str).tolist()
        elif isinstance(model_input, str):
            texts = [model_input]
        else:
            texts = [str(t) for t in model_input]
        p = self.p_ai(texts)
        return pd.DataFrame({"p_ai": p, "label": (p >= self.threshold).map({True: "ai", False: "human"})})
