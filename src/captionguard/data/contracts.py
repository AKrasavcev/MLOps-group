"""Data contract for processed and drift datasets (docs/contracts.md, AGENTS.md §3).

Used as hard checks at the end of `prepare` and by tests/data/test_contracts.py.
"""
from __future__ import annotations

import pandas as pd

from captionguard.text import MIN_WORDS, count_words

COLUMNS = ["item_id", "text", "label", "source", "n_words"]
HUMAN, AI = 0, 1
EXCLUDED_COLUMNS = ("caption_attribute_prediction",)  # dataset authors advise against it
REQUIRED_MANIFEST_KEYS = ("hf_id", "url", "revision", "license", "license_source", "role", "files")


class ContractError(ValueError):
    pass


def check_processed(df: pd.DataFrame, min_words: int = MIN_WORDS) -> list[str]:
    """All contract violations of one processed/drift frame (empty list = valid)."""
    errors = []
    if list(df.columns) != COLUMNS:
        return [f"columns {list(df.columns)} != {COLUMNS}"]
    if df.empty:
        errors.append("no rows")
    for col in COLUMNS:
        if df[col].isna().any():
            errors.append(f"{col} has nulls")
    if not set(df["label"].unique()) <= {HUMAN, AI}:
        errors.append(f"labels {sorted(df['label'].unique())} not in {{0, 1}}")
    if (df["n_words"] < min_words).any():
        errors.append(f"{int((df['n_words'] < min_words).sum())} rows with fewer than {min_words} words")
    if not df["text"].map(count_words).equals(df["n_words"]):
        errors.append("n_words does not match count_words(text)")
    if df.duplicated(["item_id", "source"]).any():
        errors.append("duplicate (item_id, source) rows")
    return errors


def item_overlap(train: pd.DataFrame, test: pd.DataFrame) -> int:
    """Number of clip ids (ytid) present in both splits. Must be 0: rows of one clip are near-duplicates."""
    return len(set(train["item_id"]) & set(test["item_id"]))


def validate_split(train: pd.DataFrame, test: pd.DataFrame, min_words: int = MIN_WORDS) -> None:
    errors = [f"train: {e}" for e in check_processed(train, min_words)]
    errors += [f"test: {e}" for e in check_processed(test, min_words)]
    if (n := item_overlap(train, test)) > 0:
        errors.append(f"{n} item_ids in both train and test")
    if errors:
        raise ContractError("; ".join(errors))


def check_manifest(manifest: dict) -> list[str]:
    errors = []
    datasets = manifest.get("datasets") or {}
    if not datasets:
        return ["no datasets in manifest"]
    for name, entry in datasets.items():
        for key in REQUIRED_MANIFEST_KEYS:
            if not entry.get(key):
                errors.append(f"{name}: missing {key}")
        if len(str(entry.get("revision", ""))) != 40:
            errors.append(f"{name}: revision must be a full 40-char commit sha")
    return errors
