"""Quality gates (AGENTS.md §4, NFR-01/02): gate logic + the committed metrics/metrics.json passes."""
import json

import pytest

from captionguard import gate
from captionguard.config import METRICS_PATH, load_params

GOOD = {"f1_ai": 0.95, "fpr_human": 0.02, "baseline_f1": 0.66, "ytid_overlap": 0}


@pytest.fixture
def cfg():
    return load_params()["gate"]


def failed(metrics, cfg):
    return [g.name for g in gate.gates(metrics, cfg) if not g.passed]


def test_good_metrics_pass(cfg):
    assert failed(GOOD, cfg) == []


@pytest.mark.parametrize(("change", "name"), [
    ({"f1_ai": 0.85}, "f1_ai"),
    ({"fpr_human": 0.06}, "fpr_human"),
    ({"baseline_f1": 0.90}, "f1_ai - baseline_f1"),
    ({"ytid_overlap": 1}, "ytid_overlap"),
])
def test_each_gate_can_fail(cfg, change, name):
    assert failed({**GOOD, **change}, cfg) == [name]


def test_missing_metric_fails(cfg):
    assert "fpr_human" in failed({k: v for k, v in GOOD.items() if k != "fpr_human"}, cfg)


def test_cli_exit_codes(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(GOOD))
    assert gate.main(["--metrics", str(path)]) == 0
    assert gate.main(["--metrics", str(path), "--set", "f1_ai_min=0.99"]) == 1


def test_committed_metrics_pass_gates(cfg):
    """The metrics of the model in this commit (dvc stage `evaluate`) meet every gate."""
    assert failed(json.loads(METRICS_PATH.read_text()), cfg) == []
