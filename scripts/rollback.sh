#!/usr/bin/env bash
# Roll the API back, two ways (adapted from MLOps-BERT_Tiny scripts/rollback.sh).
#   bash scripts/rollback.sh --alias                  # MLflow @champion -> @previous, redeploy the running image on it
#   bash scripts/rollback.sh --alias --to-version 3   # @champion -> v3
#   bash scripts/rollback.sh --undo                   # kubectl rollout undo: previous image + model-version annotation
#   bash scripts/rollback.sh --undo --to-revision 4   # a given Deployment revision (kubectl rollout history)
#   bash scripts/rollback.sh --alias --to-version 3 --undo --to-revision 4   # both (cd.yml auto-rollback)
# Then the smoke test. The pods load @champion at startup, so after --undo alone they still serve the current
# @champion (only the image goes back). The old champion becomes @previous, so a second --alias undoes the first.
# Needs Python with mlflow + pyyaml for --alias ($PYTHON, default python3; the repo's src/ goes on PYTHONPATH).
set -euo pipefail
cd "$(dirname "$0")/.."

CTX=${KUBE_CONTEXT:-kind-captionguard}
NS=captionguard
DEPLOY=deployment/captionguard-api
alias="" undo="" version="" revision=""
while [ $# -gt 0 ]; do
  case "$1" in
    --alias) alias=1 ;;
    --undo) undo=1 ;;
    --to-version) version=${2:?--to-version needs a version}; shift ;;
    --to-revision) revision=${2:?--to-revision needs a revision}; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1 (see --help)" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$alias$undo" ] || { echo "say what to roll back: --alias and/or --undo (see --help)" >&2; exit 2; }

champion=""
if [ -n "$alias" ]; then
  # Always the cluster's MLflow (mlops-ci): an unset MLFLOW_TRACKING_URI would make register.py use a local sqlite.
  [[ "${MLFLOW_TRACKING_URI:-}" == http* ]] || eval "$(bash scripts/mlflow-env.sh)"
  out=$(mktemp); trap 'rm -f "$out"' EXIT
  PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" "${PYTHON:-python3}" -m captionguard.register --output "$out" rollback \
    ${version:+--to-version "$version"}
  champion=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["champion"])' "$out")
fi

if [ -n "$undo" ]; then
  kubectl --context "$CTX" -n $NS rollout undo $DEPLOY ${revision:+--to-revision="$revision"}
  kubectl --context "$CTX" -n $NS rollout status $DEPLOY --timeout="${ROLLOUT_TIMEOUT:-300s}"
else
  # Alias only: same image, pods rolled because the model-version annotation changes.
  image=$(kubectl --context "$CTX" -n $NS get $DEPLOY -o jsonpath='{.spec.template.spec.containers[0].image}')
  IMAGE="$image" SKIP_BUILD=1 bash scripts/deploy_api.sh
fi

kubectl --context "$CTX" -n $NS get $DEPLOY \
  -o jsonpath='image: {.spec.template.spec.containers[0].image}, model-version annotation: {.spec.template.metadata.annotations.captionguard/model-version}{"\n"}'
bash scripts/smoke_test.sh "$champion"
