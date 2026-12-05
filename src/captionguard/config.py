"""Repo paths and params.yaml loading."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
PARAMS_PATH = ROOT / "params.yaml"
MANIFEST_PATH = ROOT / "data" / "MANIFEST.yaml"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
DRIFT_DIR = ROOT / "data" / "drift"
MODELS_DIR = ROOT / "models"
RUN_INFO_PATH = MODELS_DIR / "run.json"
METRICS_PATH = ROOT / "metrics" / "metrics.json"


def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_params(path: Path = PARAMS_PATH) -> dict[str, Any]:
    return load_yaml(path)


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    return load_yaml(path)
