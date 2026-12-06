"""Quality gate (AGENTS.md §4): exit 1 if any gate fails. Adapted from MLOps-BERT_Tiny quality_gate.py.

  python -m captionguard.gate                           # metrics/metrics.json vs params.yaml gate
  python -m captionguard.gate --set f1_ai_min=0.999     # override a threshold (red-run demo)

Gates: f1_ai >= f1_ai_min, fpr_human <= fpr_human_max, f1_ai - baseline_f1 >= baseline_margin_min,
ytid_overlap <= ytid_overlap_max. In GitHub Actions the table also goes to $GITHUB_STEP_SUMMARY.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from captionguard.config import METRICS_PATH, load_params


@dataclass
class Gate:
    name: str
    value: float | None
    op: str          # ">=" or "<="
    limit: float

    @property
    def passed(self) -> bool:
        if self.value is None:
            return False
        return self.value >= self.limit if self.op == ">=" else self.value <= self.limit

    def row(self) -> str:
        value = "missing" if self.value is None else f"{self.value:.4f}"
        return f"| {'PASS' if self.passed else 'FAIL'} | `{self.name}` | {value} | {self.op} {self.limit:g} |"


def gates(metrics: dict, cfg: dict) -> list[Gate]:
    f1, base = metrics.get("f1_ai"), metrics.get("baseline_f1")
    return [
        Gate("f1_ai", f1, ">=", float(cfg["f1_ai_min"])),
        Gate("fpr_human", metrics.get("fpr_human"), "<=", float(cfg["fpr_human_max"])),
        Gate("f1_ai - baseline_f1", None if f1 is None or base is None else f1 - base, ">=",
             float(cfg["baseline_margin_min"])),
        Gate("ytid_overlap", metrics.get("ytid_overlap"), "<=", float(cfg["ytid_overlap_max"])),
    ]


def table(results: list[Gate]) -> str:
    ok = all(g.passed for g in results)
    lines = [f"### Quality gate: {'passed' if ok else 'FAILED'}", "", "| result | gate | value | limit |",
             "|---|---|---|---|", *[g.row() for g in results]]
    return "\n".join(lines) + "\n"


def parse_overrides(pairs: list[str]) -> dict[str, float]:
    out = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        out[key] = float(value)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail when the model misses any quality gate.")
    parser.add_argument("--metrics", type=Path, default=METRICS_PATH)
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE",
                        help="override a gate limit, e.g. f1_ai_min=0.999")
    args = parser.parse_args(argv)

    cfg = {**load_params()["gate"], **parse_overrides(args.overrides)}
    metrics = json.loads(args.metrics.read_text(encoding="utf-8"))
    results = gates(metrics, cfg)
    report = table(results)
    print(report)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report)
    return 0 if all(g.passed for g in results) else 1


if __name__ == "__main__":
    sys.exit(main())
