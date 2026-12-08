"""Send a drift scenario to the running API: /predict, then /feedback with the true label.

  python -m captionguard.monitoring.replay s4                 # make replay S=s4
  python -m captionguard.monitoring.replay s4 --url https://...

Half of the texts come from the scenario, the other half from LP-MC with the opposite label. So the human/ai
balance always stays 50/50, and any drift comes from the new texts, not from a changed balance.
"""
from __future__ import annotations

import argparse

import pandas as pd
import requests

from captionguard.config import DRIFT_DIR

SCENARIOS = {
    "s1": "s1_lpmc_test",   # normal traffic
    "s2": "s2_msd",         # ai: same generator, new music
    "s3": "s3_cc_test",     # ai: new generator
    "s4": "s4_sdd_test",    # human: new writers
}
LABELS = {0: "human", 1: "ai"}


def build(scenario: str, n: int = 500, seed: int = 42) -> pd.DataFrame:
    """n texts (fewer if the scenario is small: s4 has 131), shuffled."""
    normal = pd.read_parquet(DRIFT_DIR / "s1_lpmc_test.parquet")
    if scenario == "s1":
        new, other = normal[normal["label"] == 0], normal[normal["label"] == 1]
    else:
        new = pd.read_parquet(DRIFT_DIR / f"{SCENARIOS[scenario]}.parquet")
        other = normal[normal["label"] != new["label"].iloc[0]]
    half = min(n // 2, len(new))
    both = pd.concat([new.sample(half, random_state=seed), other.sample(half, random_state=seed)])
    return both.sample(frac=1, random_state=seed).reset_index(drop=True)


def replay(texts: pd.DataFrame, url: str) -> float:
    """Send everything, return the accuracy."""
    correct = 0
    with requests.Session() as http:
        for text, label in zip(texts["text"], texts["label"], strict=True):
            answer = http.post(f"{url}/predict", json={"text": text}, timeout=10)
            answer.raise_for_status()
            prediction, true_label = answer.json(), LABELS[label]
            http.post(f"{url}/feedback", timeout=10, json={
                "request_id": prediction["request_id"], "true_label": true_label}).raise_for_status()
            correct += prediction["label"] == true_label
    return correct / len(texts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay a drift scenario against the API.")
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("-n", type=int, default=500)
    args = parser.parse_args()
    texts = build(args.scenario, args.n)
    print(f"{args.scenario}: sending {len(texts)} texts to {args.url}")
    print(f"{args.scenario}: accuracy {replay(texts, args.url.rstrip('/')):.3f}")


if __name__ == "__main__":
    main()
