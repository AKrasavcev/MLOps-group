"""Lineage tags joining an MLflow run to Git and DVC (from MLOps-BERT_Tiny train.py)."""
from __future__ import annotations

import os
import subprocess

import yaml

from captionguard.config import ROOT


def git_commit() -> str:
    if sha := os.getenv("GITHUB_SHA"):
        return sha
    try:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        dirty = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "src", "params.yaml"], cwd=ROOT).returncode
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def dvc_out_md5(stage: str, path: str) -> str:
    """md5 of a stage output as recorded in dvc.lock (DVC updates the lock after every stage)."""
    lock_path = ROOT / "dvc.lock"
    if not lock_path.exists():
        return "unknown"
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8")) or {}
    for out in lock.get("stages", {}).get(stage, {}).get("outs", []):
        if out.get("path") == path:
            return str(out.get("md5", "unknown"))
    return "unknown"
