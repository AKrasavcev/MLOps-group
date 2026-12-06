"""MLflow Model Registry: register, promote, roll back. Adapted from MLOps-BERT_Tiny register.py.

  python -m captionguard.register register             # models/run.json -> new version, alias @candidate
  python -m captionguard.register register --promote   # ... and straight to @champion (first deploy)
  python -m captionguard.register register --promote --if-new   # CD: only if this run has no version yet
  python -m captionguard.register promote              # @candidate -> @champion, old champion -> @previous
  python -m captionguard.register rollback             # @champion -> @previous (a second rollback undoes it)
  python -m captionguard.register rollback --to-version 3

The API loads models:/captionguard@champion, so moving the alias + `kubectl rollout restart` is the deploy,
and the same move in reverse is the rollback. Retraining stops at @candidate until a human
approves the `production` environment, which then runs `promote`.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from captionguard.config import RUN_INFO_PATH
from captionguard.tracking import LOCAL_URI

MODEL_NAME = "captionguard"
CHAMPION, PREVIOUS, CANDIDATE = "champion", "previous", "candidate"
# test metrics copied onto the version as tags, so the registry page shows the gate values
METRIC_TAGS = ("f1_ai", "fpr_human", "roc_auc", "baseline_f1", "ytid_overlap")
LINEAGE_TAGS = ("git_commit", "dvc_data_md5", "dvc_drift_md5", "model_type", "extra_sets", "seed")


def get_alias_version(client, name: str, alias: str) -> str | None:
    try:
        return str(client.get_model_version_by_alias(name, alias).version)
    except MlflowException:
        return None


def aliases(client, name: str) -> dict[str, str | None]:
    return {a: get_alias_version(client, name, a) for a in (CHAMPION, PREVIOUS, CANDIDATE)}


def promote(client, name: str, version: str) -> dict[str, str | None]:
    """Make `version` champion; the old champion (if different) becomes previous; candidate is cleared."""
    old = get_alias_version(client, name, CHAMPION)
    if old is not None and old != version:
        client.set_registered_model_alias(name, PREVIOUS, old)
    client.set_registered_model_alias(name, CHAMPION, version)
    if get_alias_version(client, name, CANDIDATE) == version:
        client.delete_registered_model_alias(name, CANDIDATE)
    return aliases(client, name)


def promote_candidate(client, name: str) -> dict[str, str | None]:
    candidate = get_alias_version(client, name, CANDIDATE)
    if candidate is None:
        raise SystemExit(f"{name} has no @{CANDIDATE}; run `register` first.")
    return {"promoted": candidate, **promote(client, name, candidate)}


def rollback(client, name: str, to_version: str | None = None) -> dict[str, str | None]:
    current = get_alias_version(client, name, CHAMPION)
    target = str(to_version) if to_version is not None else get_alias_version(client, name, PREVIOUS)
    if target is None:
        raise SystemExit(f"{name} has no @{PREVIOUS}; pass --to-version <n>.")
    if target == current:
        raise SystemExit(f"{name} v{target} is already @{CHAMPION}.")
    client.get_model_version(name, target)  # clear error if the version does not exist
    return {"rolled_back_from": current, **promote(client, name, target)}


def version_tags(run) -> dict[str, str]:
    tags = {"run_id": run.info.run_id, "registered_at": datetime.now(UTC).isoformat(timespec="seconds")}
    for key in LINEAGE_TAGS:
        tags[key] = run.data.tags.get(key, "unknown")
    tags["threshold"] = str(run.data.params.get("threshold", "unknown"))
    for key in METRIC_TAGS:
        if (value := run.data.metrics.get(f"test_{key}")) is not None:
            tags[key] = f"{value:.4f}"
    return tags


def find_version(client, name: str, run_id: str) -> str | None:
    """Newest registered version made from `run_id`, or None."""
    found = client.search_model_versions(f"name='{name}' and run_id='{run_id}'")
    return str(max(int(v.version) for v in found)) if found else None


def register(run_info: dict, name: str = MODEL_NAME, to_champion: bool = False, client=None,
             if_new: bool = False) -> dict[str, object]:
    """New version from run_info. `champion_before` lets CD roll the alias back if the deploy fails.

    if_new (CD): when this run already has a version, register nothing and leave the aliases alone, so a
    code-only push does not undo a retrain promotion or a rollback (`registered` is then False).
    """
    client = client or MlflowClient()
    before = get_alias_version(client, name, CHAMPION)
    if if_new and (existing := find_version(client, name, run_info["run_id"])) is not None:
        return {"model_name": name, "version": existing, "run_id": run_info["run_id"], "registered": False,
                "champion_before": before, **aliases(client, name)}
    run = client.get_run(run_info["run_id"])  # fails early if the run is not on this server
    version = str(mlflow.register_model(run_info["model_uri"], name).version)
    tags = version_tags(run)
    for key, value in tags.items():
        client.set_model_version_tag(name, version, key, value)
    client.update_model_version(name, version, description=(
        f"{tags['model_type']} from run {run_info['run_id']} (git {tags['git_commit'][:12]}): "
        f"f1_ai={tags.get('f1_ai', '?')} fpr_human={tags.get('fpr_human', '?')}"))
    if to_champion:
        result = promote(client, name, version)
    else:
        client.set_registered_model_alias(name, CANDIDATE, version)
        result = aliases(client, name)
    return {"model_name": name, "version": version, "run_id": run_info["run_id"], "registered": True,
            "champion_before": before, **result}


def load_run_info(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"{path} does not exist; run `make train` first.")
    info = json.loads(path.read_text(encoding="utf-8"))
    if info.get("tracking_uri") == "local" and os.getenv("MLFLOW_TRACKING_URI", "").startswith("http"):
        raise SystemExit("models/run.json is from a local (draft) run; re-run `make train` against this server.")
    return info


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Register / promote / roll back captionguard in MLflow.")
    parser.add_argument("--model-name", default=MODEL_NAME)
    parser.add_argument("--output", type=Path, help="also write the result JSON here (CI)")
    sub = parser.add_subparsers(dest="command", required=True)
    reg = sub.add_parser("register", help="new version from models/run.json, alias @candidate")
    reg.add_argument("--promote", action="store_true", help="make it @champion right away")
    reg.add_argument("--if-new", action="store_true", help="skip (aliases untouched) if this run has a version")
    sub.add_parser("promote", help="@candidate -> @champion")
    rb = sub.add_parser("rollback", help="@champion -> @previous")
    rb.add_argument("--to-version")
    args = parser.parse_args(argv)

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI") or LOCAL_URI)
    client = MlflowClient()
    if args.command == "register":
        result = register(load_run_info(RUN_INFO_PATH), args.model_name, args.promote, client, args.if_new)
    elif args.command == "promote":
        result = promote_candidate(client, args.model_name)
    else:
        result = rollback(client, args.model_name, args.to_version)
    print(json.dumps(result, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
