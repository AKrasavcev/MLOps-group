"""End-to-end tests against the running kind cluster. `make e2e` runs them (about 6 minutes); `make test` skips them.

They send real traffic, kill a pod and fire real alerts, so tell the team before you run them on prod.
"""
import json
import os
import subprocess
import time
from urllib.parse import quote

import pytest
import requests

from captionguard.config import ROOT
from captionguard.monitoring.replay import build, replay

pytestmark = pytest.mark.skipif(os.getenv("E2E") != "1", reason="needs the cluster: make e2e")

API = os.getenv("API_URL", "http://localhost:8000")
TEXT = ("A warm acoustic folk song with gentle fingerpicked guitar, soft male vocals and a slow steady rhythm "
        "that feels calm.")
PROMETHEUS = "/api/v1/namespaces/monitoring/services/kube-prometheus-stack-prometheus:9090/proxy/api/v1/query?query="


def kubectl(*args: str) -> str:
    return subprocess.run(["kubectl", "--context", "kind-captionguard", "-n", "captionguard", *args],
                          check=True, capture_output=True, text=True).stdout


def wait_until(condition, timeout: float, what: str) -> float:
    """Seconds until condition() is true. Fails after `timeout` seconds."""
    start = time.monotonic()
    while not condition():
        if time.monotonic() - start > timeout:
            pytest.fail(f"{what}: not within {timeout:.0f} s")
        time.sleep(1)
    return time.monotonic() - start


def ready_pods() -> set[str]:
    pods = json.loads(kubectl("get", "pods", "-l", "app=captionguard-api", "-o", "json"))["items"]
    return {p["metadata"]["name"] for p in pods
            if "deletionTimestamp" not in p["metadata"]
            and any(c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", []))}


def firing_alerts() -> set[str]:
    query = 'ALERTS{alertstate="firing", alertname=~"DataDrift|LowLiveAccuracy"}'
    result = json.loads(kubectl("get", "--raw", PROMETHEUS + quote(query)))["data"]["result"]
    return {r["metric"]["alertname"] for r in result}


def send(scenario: str) -> float:
    """Replay a scenario, then run the drift check on it."""
    texts = build(scenario)
    accuracy = replay(texts, API)
    subprocess.run(["make", "drift"], cwd=ROOT, check=True)
    print(f"{scenario}: {len(texts)} requests, accuracy {accuracy:.3f}")
    return accuracy


def test_deployed_api_serves_the_expected_model():
    """Deploy -> /health -> /predict. The smoke test also checks the 422 for short texts."""
    deployment = json.loads(kubectl("get", "deployment", "captionguard-api", "-o", "json"))
    version = deployment["spec"]["template"]["metadata"]["annotations"]["captionguard/model-version"]
    subprocess.run(["bash", "scripts/smoke_test.sh", version], cwd=ROOT, check=True,
                   env={**os.environ, "API_URL": API})


def test_killed_pod_is_replaced_within_30_seconds():
    """NFR-04."""
    before = ready_pods()
    victim = sorted(before)[0]
    kubectl("delete", "pod", victim, "--grace-period=0", "--force")   # like a crash: no clean shutdown
    failed = 0

    def recovered() -> bool:
        nonlocal failed
        try:
            failed += requests.post(f"{API}/predict", json={"text": TEXT}, timeout=2).status_code != 200
        except requests.RequestException:
            failed += 1
        return len(ready_pods() - {victim}) >= len(before)

    seconds = wait_until(recovered, 30, f"{len(before)} ready pods again")
    print(f"NFR-04: killed {victim}, back to {len(before)} ready pods after {seconds:.0f} s, {failed} failed requests")
    assert requests.post(f"{API}/predict", json={"text": TEXT}, timeout=5).status_code == 200


def test_s4_fires_the_alerts():
    """NFR-06: S4 is detected within 500 requests. LowLiveAccuracy is expected only if the served model fails on S4,
    so the test also holds for the retrained model."""
    send("s1")   # start from normal traffic
    wait_until(lambda: not firing_alerts(), 180, "no alerts on normal traffic")
    try:
        accuracy = send("s4")
        expected = {"DataDrift"} | ({"LowLiveAccuracy"} if accuracy < 0.85 else set())
        seconds = wait_until(lambda: firing_alerts() == expected, 240, f"alerts {sorted(expected)}")
        print(f"NFR-06: {sorted(expected)} firing {seconds:.0f} s after the S4 drift check")
    finally:
        send("s1")   # leave the cluster with normal traffic, so the alerts clear
