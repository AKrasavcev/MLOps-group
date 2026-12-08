"""Every alert needs a runbook section with the same name."""
import json

import yaml

from captionguard.config import ROOT


def alerts() -> set[str]:
    rule = yaml.safe_load((ROOT / "k8s/api/alerts.yaml").read_text())
    return {r["alert"] for g in rule["spec"]["groups"] for r in g["rules"]}


def test_every_alert_has_a_runbook_section():
    runbook = (ROOT / "docs/runbook.md").read_text().splitlines()
    assert alerts() == {"HighLatency", "HighErrorRate", "LowLiveAccuracy", "DataDrift"}
    assert [a for a in alerts() if f"## {a}" not in runbook] == []


def test_dashboard_is_valid_json():
    dashboard = json.loads((ROOT / "k8s/api/dashboard.json").read_text())
    assert dashboard["uid"] == "captionguard"
