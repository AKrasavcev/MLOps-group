"""Length-only baseline (AGENTS.md §4): logistic regression on the word count.

The real model must beat it by >= 0.10 F1, which shows it learns more than "AI captions are shorter".
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler


def length_features(texts) -> np.ndarray:
    """Column vector [log(1 + n_words)] for an iterable of strings. Module-level so the pipeline pickles."""
    return np.log1p(np.array([len(str(t).split()) for t in texts], dtype=float)).reshape(-1, 1)


def make_baseline(seed: int) -> Pipeline:
    return Pipeline([
        ("length", FunctionTransformer(length_features)),
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(random_state=seed)),
    ])
