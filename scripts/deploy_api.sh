#!/usr/bin/env bash
# Deploy the CaptionGuard API (k8s/api) to the kind cluster and wait for the rollout.
#   bash scripts/deploy_api.sh                 # build captionguard/api:sha-<git sha>, kind load, deploy
#   BUILD_ONLY=1 bash scripts/deploy_api.sh    # only build the image (make image)
#   IMAGE=ghcr.io/... SKIP_BUILD=1 bash ...    # deploy an image built elsewhere (CD, cd.yml): docker pull
#                                              # if missing, kind load (kind itself never pulls from GHCR)
# The image tag is the git SHA (with -dirty for uncommitted changes), never `latest`.
# The pod annotation captionguard/model-version = the current @champion version, so after a
# `register promote` / `rollback`, running this again rolls the pods onto the new version.
set -euo pipefail
cd "$(dirname "$0")/.."

CTX=${KUBE_CONTEXT:-kind-captionguard}
CLUSTER=${KIND_CLUSTER:-captionguard}
NS=captionguard
MLFLOW=${MLFLOW_HOST_URI:-http://localhost:5000}
MODEL=${MODEL_NAME:-captionguard}
ALIAS=${MODEL_ALIAS:-champion}

sha=$(git rev-parse HEAD)
tag="sha-${sha:0:12}"
[ -z "$(git status --porcelain -- src pyproject.toml requirements-api.txt docker/Dockerfile.api)" ] || tag="$tag-dirty"
IMAGE=${IMAGE:-captionguard/api:$tag}

if [ "${SKIP_BUILD:-}" != 1 ]; then
  docker build -q -f docker/Dockerfile.api --build-arg GIT_COMMIT="$sha" -t "$IMAGE" .
  [ "${BUILD_ONLY:-}" != 1 ] || { echo "built $IMAGE"; exit 0; }
else
  docker image inspect "$IMAGE" > /dev/null 2>&1 || docker pull -q "$IMAGE"
fi
kind load docker-image "$IMAGE" --name "$CLUSTER"

# Champion version from the registry (mlops-ci login from the cluster Secret). Fails if there is no champion.
get() { kubectl --context "$CTX" -n $NS get secret mlflow-client -o jsonpath="{.data.$1}" | base64 -d; }
version=$(curl -sf -u "$(get MLFLOW_TRACKING_USERNAME):$(get MLFLOW_TRACKING_PASSWORD)" \
  "$MLFLOW/api/2.0/mlflow/registered-models/alias?name=$MODEL&alias=$ALIAS" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["model_version"]["version"])') \
  || { echo "no $MODEL@$ALIAS in $MLFLOW (register a model first: python -m captionguard.register register --promote)" >&2; exit 1; }
echo "image $IMAGE, $MODEL@$ALIAS = version $version"

# Overlay in a temp dir: kustomize accepts only relative paths, so copy the base next to it.
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
cp -r k8s/api "$tmp/base"
cat > "$tmp/kustomization.yaml" <<EOF
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources: [base]
images:
  - name: captionguard-api
    newName: ${IMAGE%:*}
    newTag: ${IMAGE##*:}
patches:
  - patch: |
      apiVersion: apps/v1
      kind: Deployment
      metadata: {name: captionguard-api}
      spec:
        template:
          metadata:
            annotations: {captionguard/model-version: "$version"}
          spec:
            containers:
              - name: api
                env: [{name: IMAGE, value: "$IMAGE"}]
EOF
kubectl --context "$CTX" apply -k "$tmp"
kubectl --context "$CTX" -n $NS rollout status deployment/captionguard-api --timeout="${ROLLOUT_TIMEOUT:-300s}"
