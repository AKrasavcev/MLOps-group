"""Evaluate models/model and models/baseline on the LP-MC test split -> metrics/metrics.json (+ MLflow).

  python -m captionguard.evaluate       # (dvc stage `evaluate`)

metrics.json is flat (gate script and MLflow read the same keys, docs/contracts.md):
- f1_ai, precision_ai, recall_ai, fpr_human, accuracy, roc_auc, threshold, n_test
- baseline_f1, baseline_roc_auc
- ytid_overlap: item_ids in both training data and test (gate: must be 0)
- fpr_by_len.<bucket>, fpr_by_source.<source>, recall_by_source.<source>   (model card slices)
- drift.<set>.recall_ai (all-ai sets) / drift.<set>.fpr_human (all-human sets): reported, not gated
"""
from __future__ import annotations

import json
import math

import mlflow
import mlflow.pyfunc
import pandas as pd

from captionguard.config import DRIFT_DIR, METRICS_PATH, PROCESSED_DIR, ROOT, RUN_INFO_PATH, load_params
from captionguard.data.contracts import AI, HUMAN, item_overlap
from captionguard.metrics import binary_metrics, fpr, length_bucket
from captionguard.tracking import setup
from captionguard.train import load_training_data

DRIFT_EVAL_SETS = ("s2_msd", "s3_cc_test", "s4_sdd_test")


def predict(model, df: pd.DataFrame) -> pd.DataFrame:
    out = model.predict(df[["text"]])
    return df.assign(p_ai=out["p_ai"].to_numpy(), pred=(out["label"] == "ai").astype(int).to_numpy())


def slice_metrics(scored: pd.DataFrame) -> dict[str, float]:
    out = {}
    humans = scored[scored["label"] == HUMAN]
    for bucket, part in humans.groupby(humans["n_words"].map(length_bucket)):
        out[f"fpr_by_len.{bucket}"] = fpr(part["label"], part["pred"])
        out[f"n_human_by_len.{bucket}"] = len(part)
    for source, part in scored.groupby("source"):
        if (part["label"] == HUMAN).all():
            out[f"fpr_by_source.{source}"] = fpr(part["label"], part["pred"])
        else:
            out[f"recall_by_source.{source}"] = float(part.loc[part["label"] == AI, "pred"].mean())
    return out


def drift_metrics(model) -> dict[str, float]:
    out = {}
    for name in DRIFT_EVAL_SETS:
        path = DRIFT_DIR / f"{name}.parquet"
        if not path.exists():
            continue
        scored = predict(model, pd.read_parquet(path))
        labels = set(scored["label"])
        if labels == {AI}:
            out[f"drift.{name}.recall_ai"] = float(scored["pred"].mean())
        elif labels == {HUMAN}:
            out[f"drift.{name}.fpr_human"] = float(scored["pred"].mean())
        out[f"drift.{name}.n"] = len(scored)
    return out


def evaluate(params: dict) -> dict[str, float]:
    test = pd.read_parquet(PROCESSED_DIR / "test.parquet")
    model = mlflow.pyfunc.load_model(str(ROOT / "models" / "model"))
    baseline = mlflow.pyfunc.load_model(str(ROOT / "models" / "baseline"))
    impl, base_impl = model.unwrap_python_model(), baseline.unwrap_python_model()

    scored = predict(model, test)
    base_scored = predict(baseline, test)
    base = binary_metrics(base_scored["label"], base_scored["p_ai"], base_impl.threshold)
    metrics = {
        **binary_metrics(scored["label"], scored["p_ai"], impl.threshold),
        "threshold": impl.threshold,
        "n_test": len(test),
        "baseline_f1": base["f1_ai"],
        "baseline_roc_auc": base.get("roc_auc", float("nan")),
        "ytid_overlap": item_overlap(load_training_data(params), test),
        **slice_metrics(scored),
        **drift_metrics(model),
    }
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in metrics.items()}


def main() -> None:
    params = load_params()
    metrics = evaluate(params)
    METRICS_PATH.parent.mkdir(exist_ok=True)
    METRICS_PATH.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("f1_ai", "fpr_human", "roc_auc", "baseline_f1", "ytid_overlap")}))

    run_info = json.loads(RUN_INFO_PATH.read_text(encoding="utf-8"))
    setup(params["mlflow"]["experiment"])
    with mlflow.start_run(run_id=run_info["run_id"]):
        mlflow.log_metrics({f"test_{k}": float(v) for k, v in metrics.items() if not math.isnan(float(v))})
        mlflow.log_artifact(str(METRICS_PATH))


if __name__ == "__main__":
    main()
