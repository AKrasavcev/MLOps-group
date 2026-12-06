"""Train the length baseline and the configured model, pick the threshold, log both to MLflow.

  python -m captionguard.train          # (dvc stage `train`) reads params.yaml

- Validation for the threshold is carved out of train by item_id (GroupShuffleSplit), never by row.
- Model threshold: best F1 on validation among thresholds with FPR(human) <= threshold.max_val_fpr
  (protects human writers).
- Baseline threshold: best F1 on validation (gives the baseline its best shot, so the +0.10 gate is fair).
- train.extra_sets lists drift sets to add to the training data. Only s4_sdd_train is allowed (S4 retrain).

Outputs: models/model and models/baseline (MLflow pyfunc dirs, DVC-tracked) and models/run.json
(run ids + model URI, read by evaluate and register).
"""
from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import sklearn
from mlflow.models import infer_signature
from sklearn.model_selection import GroupShuffleSplit

from captionguard.config import DRIFT_DIR, MODELS_DIR, PROCESSED_DIR, ROOT, RUN_INFO_PATH, load_params
from captionguard.data.contracts import item_overlap
from captionguard.lineage import dvc_out_md5, git_commit
from captionguard.metrics import binary_metrics, threshold_max_f1, threshold_max_f1_under_fpr
from captionguard.models.baseline import make_baseline
from captionguard.models.pyfunc import CaptionGuardModel
from captionguard.models.tfidf import make_tfidf
from captionguard.tracking import setup

ALLOWED_EXTRA_SETS = {"s4_sdd_train"}  # only S4 train may be trained on
CODE_PATH = str(ROOT / "src" / "captionguard")
INPUT_EXAMPLE = pd.DataFrame({"text": [
    "A mellow acoustic folk song with soft female vocals, fingerpicked guitar and a gentle violin melody "
    "that feels warm and nostalgic.",
]})


def pip_requirements() -> list[str]:
    return [f"mlflow=={mlflow.__version__}", f"scikit-learn=={sklearn.__version__}",
            f"pandas=={pd.__version__}", f"numpy=={np.__version__}"]


def load_training_data(params: dict) -> pd.DataFrame:
    extra = list(params["train"].get("extra_sets") or [])
    if bad := set(extra) - ALLOWED_EXTRA_SETS:  # checked before any file is read
        raise SystemExit(f"train.extra_sets may only contain {sorted(ALLOWED_EXTRA_SETS)}, got {sorted(bad)}")
    frames = [pd.read_parquet(PROCESSED_DIR / "train.parquet")]
    frames += [pd.read_parquet(DRIFT_DIR / f"{name}.parquet") for name in extra]
    return pd.concat(frames, ignore_index=True)


def grouped_split(df: pd.DataFrame, val_fraction: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    splitter = GroupShuffleSplit(n_splits=1, test_size=val_fraction, random_state=seed)
    fit_idx, val_idx = next(splitter.split(df, groups=df["item_id"]))
    return df.iloc[fit_idx].reset_index(drop=True), df.iloc[val_idx].reset_index(drop=True)


def subsample(df: pd.DataFrame, fraction: float, seed: int) -> pd.DataFrame:
    """Keep a fraction of the clips (by item_id). Only the weak demo model uses fraction < 1."""
    if fraction >= 1.0:
        return df
    ids = df["item_id"].drop_duplicates().sample(frac=fraction, random_state=seed)
    return df[df["item_id"].isin(set(ids))].reset_index(drop=True)


def build_model(params: dict, seed: int):
    model_type = params["model"]["type"]
    if model_type == "baseline":
        return make_baseline(seed)
    if model_type not in params["model"]:
        raise SystemExit(f"params.yaml model.type={model_type!r} has no model.{model_type} section")
    return make_tfidf(params["model"][model_type], seed)


def flat_params(prefix: str, cfg: dict) -> dict[str, object]:
    return {f"{prefix}.{k}": v for k, v in cfg.items()}


def save_pyfunc(model: CaptionGuardModel, path: Path, signature) -> None:
    shutil.rmtree(path, ignore_errors=True)
    mlflow.pyfunc.save_model(path=str(path), python_model=model, code_paths=[CODE_PATH], signature=signature,
                             input_example=INPUT_EXAMPLE, pip_requirements=pip_requirements())


def log_pyfunc(model: CaptionGuardModel, signature) -> str:
    info = mlflow.pyfunc.log_model(name="model", python_model=model, code_paths=[CODE_PATH], signature=signature,
                                   input_example=INPUT_EXAMPLE, pip_requirements=pip_requirements())
    return info.model_uri


def main() -> None:
    params = load_params()
    seed = int(params["seed"])
    random.seed(seed)
    np.random.seed(seed)
    tcfg, model_type = params["train"], params["model"]["type"]

    data = load_training_data(params)
    test = pd.read_parquet(PROCESSED_DIR / "test.parquet")
    if (overlap := item_overlap(data, test)) > 0:
        raise SystemExit(f"{overlap} item_ids in both training data and test")
    fit, val = grouped_split(data, float(tcfg["val_fraction"]), seed)
    fit_model = subsample(fit, float(params["model"].get(model_type, {}).get("train_fraction", 1.0)), seed)
    print(f"training rows: fit={len(fit_model)} val={len(val)} (extra_sets={tcfg.get('extra_sets') or []})")

    uri = setup(params["mlflow"]["experiment"])
    lineage = {"git_commit": git_commit(), "dvc_data_md5": dvc_out_md5("prepare", "data/processed"),
               "dvc_drift_md5": dvc_out_md5("prepare_drift", "data/drift"), "seed": str(seed)}
    MODELS_DIR.mkdir(exist_ok=True)

    with mlflow.start_run(run_name=f"{model_type}") as run:
        mlflow.set_tags({**lineage, "model_type": model_type, "role": "candidate_model",
                         "extra_sets": ",".join(tcfg.get("extra_sets") or []) or "none"})
        mlflow.log_input(mlflow.data.from_pandas(fit_model, source="data/processed/train.parquet",
                                                 name="train_fit", targets="label"), context="training")
        mlflow.log_input(mlflow.data.from_pandas(val, source="data/processed/train.parquet",
                                                 name="train_val", targets="label"), context="validation")
        mlflow.log_input(mlflow.data.from_pandas(test, source="data/processed/test.parquet",
                                                 name="test", targets="label"), context="test")

        # baseline: its own nested run, so it shows up next to the model in the experiment
        with mlflow.start_run(run_name="baseline-length", nested=True) as base_run:
            mlflow.set_tags({**lineage, "model_type": "baseline", "role": "baseline"})
            baseline = make_baseline(seed).fit(fit["text"], fit["label"])
            base_p = baseline.predict_proba(val["text"])[:, 1]
            base_threshold = threshold_max_f1(val["label"], base_p)
            mlflow.log_params({"model_type": "baseline", "threshold": base_threshold, "seed": seed})
            mlflow.log_metrics({f"val_{k}": v for k, v in binary_metrics(val["label"], base_p, base_threshold).items()})
            base_model = CaptionGuardModel(baseline, base_threshold, "baseline")
            signature = infer_signature(INPUT_EXAMPLE, base_model.predict(None, INPUT_EXAMPLE))
            save_pyfunc(base_model, MODELS_DIR / "baseline", signature)

        pipeline = build_model(params, seed).fit(fit_model["text"], fit_model["label"])
        val_p = pipeline.predict_proba(val["text"])[:, 1]
        threshold = threshold_max_f1_under_fpr(val["label"], val_p, float(params["threshold"]["max_val_fpr"]))
        model = CaptionGuardModel(pipeline, threshold, model_type)

        mlflow.log_params({"model_type": model_type, "threshold": threshold, "seed": seed,
                           "n_fit": len(fit_model), "n_val": len(val),
                           **flat_params("train", tcfg), **flat_params("threshold", params["threshold"]),
                           **flat_params("prepare", params["prepare"]),
                           **flat_params(f"model.{model_type}", params["model"].get(model_type, {}))})
        mlflow.log_metrics({f"val_{k}": v for k, v in binary_metrics(val["label"], val_p, threshold).items()})
        save_pyfunc(model, MODELS_DIR / "model", signature)
        model_uri = log_pyfunc(model, signature)

    info = {"run_id": run.info.run_id, "baseline_run_id": base_run.info.run_id, "model_uri": model_uri,
            "model_type": model_type, "threshold": threshold, "baseline_threshold": base_threshold,
            "tracking_uri": uri if uri.startswith("http") else "local"}
    RUN_INFO_PATH.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
