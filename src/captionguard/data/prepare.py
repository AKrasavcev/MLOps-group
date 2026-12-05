"""LP-MusicCaps-MC raw -> data/processed/{train,test}.parquet (contract schema).

  python -m captionguard.data.prepare

Rules (AGENTS.md §3):
- The split is LP-MC's own train/test split. It is by clip, so no ytid is in both; validate_split checks it.
- Balance: per clip, the human caption plus ONE LLM caption, drawn with a seeded RNG from the LLM
  columns that have at least `min_words` words. That gives ~1:1 classes without class weights.
- Texts with fewer than `min_words` words are dropped (the API rejects them with 422).
- caption_attribute_prediction is never read.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from captionguard.config import PROCESSED_DIR, RAW_DIR, load_params
from captionguard.data.contracts import AI, COLUMNS, EXCLUDED_COLUMNS, HUMAN, validate_split
from captionguard.text import count_words


def source_name(column: str, human: bool = False) -> str:
    return "lpmc_human" if human else "lpmc_" + column.removeprefix("caption_")


def prepare_split(raw: pd.DataFrame, cfg: dict, rng: np.random.Generator) -> pd.DataFrame:
    human_col, ai_cols, min_words = cfg["human_column"], list(cfg["ai_columns"]), int(cfg["min_words"])
    bad = set(ai_cols + [human_col]) & set(EXCLUDED_COLUMNS)
    if bad:
        raise ValueError(f"excluded columns in config: {sorted(bad)}")

    raw = raw[["ytid", human_col, *ai_cols]].sort_values("ytid", kind="stable")  # stable order -> same draws
    rows = []
    for rec in raw.itertuples(index=False):
        values = dict(zip(["ytid", human_col, *ai_cols], rec, strict=True))
        human = str(values[human_col] or "").strip()
        if count_words(human) >= min_words:
            rows.append((values["ytid"], human, HUMAN, source_name(human_col, human=True)))
        eligible = [c for c in ai_cols if count_words(str(values[c] or "")) >= min_words]
        if eligible:
            col = eligible[rng.integers(len(eligible))]
            rows.append((values["ytid"], str(values[col]).strip(), AI, source_name(col)))

    df = pd.DataFrame(rows, columns=["item_id", "text", "label", "source"])
    df["n_words"] = df["text"].map(count_words)
    df["label"] = df["label"].astype("int64")
    df["n_words"] = df["n_words"].astype("int64")
    return df[COLUMNS]


def summary(name: str, raw: pd.DataFrame, df: pd.DataFrame) -> str:
    counts = df["label"].value_counts().to_dict()
    by_source = df["source"].value_counts().to_dict()
    return (f"{name}: {len(raw)} clips -> {len(df)} rows (human={counts.get(HUMAN, 0)}, ai={counts.get(AI, 0)}); "
            f"sources {by_source}")


def run(raw_dir: Path, out_dir: Path, params: dict) -> dict[str, pd.DataFrame]:
    cfg = params["prepare"]
    rng = np.random.default_rng(int(params["seed"]))
    out = {}
    for split in ("train", "test"):
        raw = pd.read_parquet(raw_dir / f"{split}.parquet")
        out[split] = prepare_split(raw, cfg, rng)
        print(summary(split, raw, out[split]))
    validate_split(out["train"], out["test"], int(cfg["min_words"]))
    out_dir.mkdir(parents=True, exist_ok=True)
    for split, df in out.items():
        df.to_parquet(out_dir / f"{split}.parquet", index=False)
    return out


def main() -> None:
    run(RAW_DIR / "lpmc", PROCESSED_DIR, load_params())


if __name__ == "__main__":
    main()
