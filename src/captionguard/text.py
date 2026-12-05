"""Text rules shared by the data pipeline and the API, so both apply the same 15-word minimum."""
from __future__ import annotations

MIN_WORDS = 15


def count_words(text: str) -> int:
    """Whitespace-separated tokens. The API rejects texts below MIN_WORDS with 422 insufficient_text."""
    return len(text.split())
