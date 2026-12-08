"""Drift check, run by the CronJob captionguard-drift (k8s/api/drift-cronjob.yaml).

Compares the last 500 texts sent to the API with the training data (reference.csv) using Evidently.
- The drift share (how many of the 6 features drifted) goes to Postgres. The API shows it on /metrics.
- The HTML report goes to MLflow, experiment "captionguard-drift".
Runs in its own Python environment (requirements-drift.txt), because Evidently does not support pandas 3.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd
import psycopg

from captionguard.api.store import SCHEMA
from captionguard.monitoring.features import REFERENCE, features

WINDOW = 500
MIN_TEXTS = 100


def check(texts):
    """(drift share, {feature: p-value}, Evidently report). A feature drifted if its K-S test has p < 0.05."""
    from evidently import Report
    from evidently.presets import DataDriftPreset

    report = Report([DataDriftPreset(num_method="ks", num_threshold=0.05)])
    result = report.run(current_data=features(texts), reference_data=pd.read_csv(REFERENCE, dtype=float))
    summary, *columns = result.dict()["metrics"]
    p_values = {m["config"]["column"]: float(m["value"]) for m in columns}
    return float(summary["value"]["share"]), p_values, result


def main() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        db.execute(SCHEMA)
        rows = db.execute("SELECT ts, text FROM predictions ORDER BY ts DESC LIMIT %s", (WINDOW,)).fetchall()
        if len(rows) < MIN_TEXTS:
            print(f"only {len(rows)} predictions, need {MIN_TEXTS}")
            return
        newest = rows[0][0]
        if db.execute("SELECT 1 FROM drift_checks WHERE newest_prediction = %s", (newest,)).fetchone():
            print("no new predictions since the last check")
            return
        share, p_values, result = check([text for _, text in rows])
        db.execute("INSERT INTO drift_checks (newest_prediction, n, drift_share) VALUES (%s, %s, %s) "
                   "ON CONFLICT DO NOTHING", (newest, len(rows), share))
    print(f"drift share {share:.2f} on {len(rows)} texts, p-values {p_values}")

    import mlflow

    mlflow.set_experiment("captionguard-drift")
    with mlflow.start_run(run_name=f"drift {share:.0%}"), tempfile.TemporaryDirectory() as tmp:
        mlflow.log_metrics({"drift_share": share, **{f"p_{k}": v for k, v in p_values.items()}})
        path = Path(tmp) / "drift_report.html"
        result.save_html(str(path))
        mlflow.log_artifact(str(path))


if __name__ == "__main__":
    main()
