"""v1: character n-gram TF-IDF (+ optional word n-grams) + LogisticRegression (AGENTS.md §4).

The same builder makes the deliberately weak v3 (red quality gate demo) with a tiny vocabulary.
"""
from __future__ import annotations

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline


def make_tfidf(cfg: dict, seed: int) -> Pipeline:
    char = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=tuple(cfg["char_ngram_range"]),
        min_df=cfg.get("min_df", 2),
        max_features=cfg.get("max_features"),
        sublinear_tf=True,
        lowercase=True,
    )
    features = char
    if cfg.get("word_ngram_range"):
        word = TfidfVectorizer(
            analyzer="word",
            ngram_range=tuple(cfg["word_ngram_range"]),
            min_df=cfg.get("min_df", 2),
            max_features=cfg.get("max_features"),
            sublinear_tf=True,
        )
        features = FeatureUnion([("char", char), ("word", word)])
    clf = LogisticRegression(C=float(cfg.get("C", 1.0)), class_weight="balanced", max_iter=2000, random_state=seed)
    return Pipeline([("tfidf", features), ("clf", clf)])
