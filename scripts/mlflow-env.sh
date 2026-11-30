#!/usr/bin/env bash
# MLflow login for the CURRENT terminal, read from cluster Secrets (nothing written to disk).
# From mlops-lab scripts/mlflow-env.sh.
#   eval "$(bash scripts/mlflow-env.sh)"      # exports MLFLOW_TRACKING_URI/USERNAME/PASSWORD (user mlops-ci)
#   bash scripts/mlflow-env.sh --admin        # admin login for the browser
set -euo pipefail
CTX=${KUBE_CONTEXT:-kind-captionguard}
get() { kubectl --context "$CTX" -n captionguard get secret "$1" -o jsonpath="{.data.$2}" | base64 -d; }

if [ "${1:-}" = "--admin" ]; then
  echo "user:     $(get mlflow-auth admin_username)"
  echo "password: $(get mlflow-auth admin_password)"
  exit 0
fi
echo "export MLFLOW_TRACKING_URI=${MLFLOW_HOST_URI:-http://localhost:5000}"
echo "export MLFLOW_TRACKING_USERNAME=$(get mlflow-client MLFLOW_TRACKING_USERNAME)"
echo "export MLFLOW_TRACKING_PASSWORD=$(get mlflow-client MLFLOW_TRACKING_PASSWORD)"
