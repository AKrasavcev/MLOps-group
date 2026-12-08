"""Numbers that describe the writing style of a text. The drift job compares them with the training data.

  python -m captionguard.monitoring.features    # training data -> reference.csv (numbers only, no texts)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REFERENCE = Path(__file__).with_name("reference.csv")
STOPWORDS = {"the", "a", "an", "and", "of", "is", "in", "with", "to", "this", "that", "it", "by", "for", "on", "are",
             "there", "be", "at"}


def describe(text: str) -> dict[str, float]:
    tokens = text.split()
    words = [t.strip(".,;:!?\"'()").lower() for t in tokens]
    sentences = max(sum(t.endswith((".", "!", "?")) for t in tokens), 1)
    n = max(len(tokens), 1)
    return {
        "n_words": len(tokens),
        "word_length": sum(map(len, words)) / n,
        "sentence_length": len(tokens) / sentences,
        "comma_rate": text.count(",") / n,
        "unique_words": len(set(words)) / n,
        "stopword_rate": sum(w in STOPWORDS for w in words) / n,
    }


def features(texts) -> pd.DataFrame:
    return pd.DataFrame([describe(t) for t in texts]).astype(float).round(4)


def main() -> None:
    from captionguard.config import PROCESSED_DIR

    train = pd.read_parquet(PROCESSED_DIR / "train.parquet")
    sample = train.groupby("label").sample(1000, random_state=42)   # 1000 human + 1000 ai
    features(sample["text"]).to_csv(REFERENCE, index=False)
    print(f"{REFERENCE}: {len(sample)} rows")


if __name__ == "__main__":
    main()
