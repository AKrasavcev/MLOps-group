"""Writes summary.md for one loadtest/run.sh result directory (Locust CSVs + HPA samples).

    python loadtest/summary.py loadtest/results/<UTC>
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

P95_MAX_MS = 150   # NFR-03
MIN_PODS = 3       # NFR-05


def aggregated(stats_csv: Path) -> dict:
    with stats_csv.open() as f:
        return next(r for r in csv.DictReader(f) if r["Name"] == "Aggregated")


def main(out: Path) -> int:
    meta = json.loads((out / "meta.json").read_text())
    rows, ok = [], True
    for run in meta["runs"]:
        a = aggregated(out / f"{run['name']}_stats.csv")
        n, fails = int(a["Request Count"]), int(a["Failure Count"])
        p95 = float(a["95%"])
        rows.append(
            f"| {run['name']} | {run['rps']} RPS × {run['hold']} s | {n} | {fails / max(n, 1):.2%} "
            f"| {float(a['Requests/s']):.1f} | {a['50%']} / **{a['95%']}** / {a['99%']} "
            f"| {float(a['Max Response Time']):.0f} |"
        )
        run["p95"], run["error_rate"] = p95, fails / max(n, 1)

    with (out / "hpa.csv").open() as f:
        hpa = list(csv.DictReader(f))
    replicas = [int(r["current"] or 0) for r in hpa]
    start, peak = (replicas[0], max(replicas)) if replicas else (0, 0)

    nfr03 = next((r for r in meta["runs"] if r["name"] == "nfr03"), None)
    checks = []
    if nfr03:
        good = nfr03["p95"] < P95_MAX_MS and nfr03["error_rate"] <= 0.01
        ok &= good
        checks.append(f"| NFR-03 | p95 < {P95_MAX_MS} ms at {nfr03['rps']} RPS, errors ≤ 1 % "
                      f"| p95 {nfr03['p95']:.0f} ms, errors {nfr03['error_rate']:.2%} | {'PASS' if good else 'FAIL'} |")
    good = peak >= MIN_PODS
    ok &= good
    checks.append(f"| NFR-05 | HPA scales out to ≥ {MIN_PODS} pods | {start} → {peak} pods "
                  f"| {'PASS' if good else 'FAIL'} |")

    timeline = "\n".join(f"| {r['time']} | {r['phase']} | {r['current']} | {r['desired']} | {r['cpu']} |" for r in hpa)
    dry = ""
    if meta["path"] != "/predict":
        dry = "\n> **Dry run** against `/health`: the numbers do not count as NFR evidence.\n"
    (out / "summary.md").write_text(f"""# Load test {out.name}
{dry}
- Target: `{meta['host']}{meta['path']}` (NodePort → kube-proxy → API pods), one TCP connection per request
- Image `{meta['image']}`, model version `{meta['model_version']}`, git `{meta['git']}`
- HPA: {meta['hpa']}
- Locust {meta['locust']}; full reports: `*_report.html`, raw stats: `*_stats.csv`, HPA events: `hpa-events.txt`

## Result

| NFR | Requirement | Measured | |
|---|---|---|---|
{chr(10).join(checks)}

## Runs

| Run | Load | Requests | Errors | RPS (incl. ramp) | p50 / p95 / p99 ms | max ms |
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

## HPA timeline (every {meta['sample_s']} s)

| Time (UTC) | Phase | Pods | Desired | CPU (of request) |
|---|---|---|---|---|
{timeline}
""")
    print((out / "summary.md").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
