"""NFR-07: re-trained metrics match the committed metrics/metrics.json within a tolerance.

  make reproduce     # dvc repro -f train + evaluate, then this check (exit 1 on mismatch)

From a clean clone: `dvc pull` first. Compares the workspace metrics.json with the version in git HEAD.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from captionguard.config import METRICS_PATH, ROOT

KEYS = ("f1_ai", "fpr_human", "roc_auc", "baseline_f1")


def compare(expected: dict, actual: dict, tolerance: float) -> list[str]:
    """One line per key; lines starting with FAIL mean the run did not reproduce."""
    lines = []
    for key in KEYS:
        exp, act = expected.get(key), actual.get(key)
        ok = exp is not None and act is not None and abs(exp - act) <= tolerance
        lines.append(f"{'PASS' if ok else 'FAIL'} {key}: committed={exp} reproduced={act}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tolerance", type=float, default=0.01)
    args = parser.parse_args(argv)
    rel = METRICS_PATH.relative_to(ROOT).as_posix()
    committed = json.loads(subprocess.check_output(["git", "show", f"HEAD:{rel}"], cwd=ROOT, text=True))
    lines = compare(committed, json.loads(METRICS_PATH.read_text(encoding="utf-8")), args.tolerance)
    print("\n".join(lines))
    return 1 if any(line.startswith("FAIL") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
