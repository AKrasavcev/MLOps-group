"""Raw drift sources -> data/drift/*.parquet, same schema as data/processed (contracts.COLUMNS).

  python -m captionguard.data.drift

| file              | source                              | label | use (AGENTS.md §9)                          |
|-------------------|-------------------------------------|-------|---------------------------------------------|
| s1_lpmc_test      | data/processed/test.parquet (copy)  | both  | S1 no drift                                 |
| s2_msd            | LP-MusicCaps-MSD test, subsample    | ai    | S2 new topic, same generator                |
| s3_cc_train       | ConceptCaps train minus test ids    | ai    | S3 retrain ONLY (train.extra_sets)          |
| s3_cc_test        | ConceptCaps test                    | ai    | S3 replay + evaluation of the retrain       |
| s4_sdd            | Song Describer (crowdsourced)       | human | S4 new human source                         |

ConceptCaps `id` is a hash of the concept (aspect combination) with several captions per id, and its
official splits share ~1.1k ids. Like the ytid rule for LP-MC, train rows whose id is in test are dropped,
so the S3 retrain is evaluated on unseen concepts.

Each file holds one source only; the replay scripts decide how to mix it with LP-MC traffic.
Texts below min_words are dropped, like in training. None of these is read by `train` unless
listed in params.yaml train.extra_sets.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from captionguard.config import DRIFT_DIR, PROCESSED_DIR, RAW_DIR, load_params
from captionguard.data.contracts import AI, COLUMNS, EXCLUDED_COLUMNS, HUMAN, ContractError, check_processed
from captionguard.text import count_words

DRIFT_SETS = ("s1_lpmc_test", "s2_msd", "s3_cc_train", "s3_cc_test", "s4_sdd")


def to_contract(item_id: pd.Series, text: pd.Series, label: int, source: str | pd.Series, min_words: int):
    df = pd.DataFrame({"item_id": item_id.astype(str).values, "text": text.astype(str).str.strip().values})
    df["label"] = np.int64(label)
    df["source"] = source if isinstance(source, str) else source.values
    df["n_words"] = df["text"].map(count_words).astype("int64")
    df = df[df["n_words"] >= min_words].drop_duplicates(["item_id", "text"])
    return df[COLUMNS].reset_index(drop=True)


def build_msd(raw: pd.DataFrame, cfg: dict, min_words: int, rng: np.random.Generator) -> pd.DataFrame:
    """One LLM caption per track (same rule as LP-MC), then a seeded subsample of `msd_sample` tracks."""
    cols = list(cfg["msd_ai_columns"])
    if set(cols) & set(EXCLUDED_COLUMNS):
        raise ValueError(f"excluded columns in drift.msd_ai_columns: {cols}")
    raw = raw[["track_id", *cols]].sort_values("track_id", kind="stable").reset_index(drop=True)
    words = np.column_stack([raw[c].fillna("").map(count_words).to_numpy() for c in cols])
    eligible = words >= min_words
    keep = eligible.any(axis=1)
    raw, eligible = raw[keep].reset_index(drop=True), eligible[keep]
    # seeded choice among the eligible columns of each row
    scores = np.where(eligible, rng.random(eligible.shape), -1.0)
    chosen = scores.argmax(axis=1)
    text = pd.Series([raw.at[i, cols[c]] for i, c in enumerate(chosen)])
    source = pd.Series(["msd_" + cols[c].removeprefix("caption_") for c in chosen])
    df = to_contract(raw["track_id"], text, AI, source, min_words)
    n = min(int(cfg["msd_sample"]), len(df))
    return df.sample(n=n, random_state=int(rng.integers(2**31))).sort_values("item_id").reset_index(drop=True)


def run(raw_dir: Path, processed_test: Path, out_dir: Path, params: dict) -> dict[str, pd.DataFrame]:
    min_words = int(params["prepare"]["min_words"])
    rng = np.random.default_rng(int(params["seed"]))
    cc_train = pd.read_parquet(raw_dir / "conceptcaps" / "train.parquet")
    cc_test = pd.read_parquet(raw_dir / "conceptcaps" / "test.parquet")
    leaked = cc_train["id"].isin(set(cc_test["id"]))
    print(f"s3_cc_train: dropped {int(leaked.sum())} of {len(cc_train)} rows whose concept id is in the test split")
    cc_train = cc_train[~leaked]
    sdd = pd.read_parquet(raw_dir / "song_describer" / "original.parquet")
    out = {
        "s1_lpmc_test": pd.read_parquet(processed_test),
        "s2_msd": build_msd(pd.read_parquet(raw_dir / "msd" / "test.parquet"), params["drift"], min_words, rng),
        "s3_cc_train": to_contract(cc_train["id"], cc_train["caption"], AI, "conceptcaps", min_words),
        "s3_cc_test": to_contract(cc_test["id"], cc_test["caption"], AI, "conceptcaps", min_words),
        "s4_sdd": to_contract(sdd["caption_id"], sdd["caption"], HUMAN, "song_describer", min_words),
    }
    errors = [f"{name}: {e}" for name, df in out.items() for e in check_processed(df, min_words)]
    if overlap := set(out["s3_cc_train"]["item_id"]) & set(out["s3_cc_test"]["item_id"]):
        errors.append(f"{len(overlap)} ConceptCaps ids in both s3_cc_train and s3_cc_test")
    if errors:
        raise ContractError("; ".join(errors))
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in out.items():
        df.to_parquet(out_dir / f"{name}.parquet", index=False)
        print(f"{name}: {len(df)} rows, labels {df['label'].value_counts().to_dict()}")
    return out


def main() -> None:
    run(RAW_DIR, PROCESSED_DIR / "test.parquet", DRIFT_DIR, load_params())


if __name__ == "__main__":
    main()
