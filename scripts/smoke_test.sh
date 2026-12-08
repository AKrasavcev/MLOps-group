#!/usr/bin/env bash
# Smoke test of the deployed API (adapted from MLOps-BERT_Tiny scripts/smoke_test.sh).
#   bash scripts/smoke_test.sh                     # /health ok, any model version
#   bash scripts/smoke_test.sh 7                   # ... and /health must report model_version 7
#   EXPECT_IMAGE=ghcr.io/...:sha-x bash scripts/smoke_test.sh 7   # ... and that image
# Then /predict: a 15+ word text -> 200 with p_ai + label; a short text -> 422.
# API_URL defaults to the kind NodePort on the host (http://localhost:8000).
set -euo pipefail

API=${API_URL:-http://localhost:8000}
EXPECTED=${1:-}
EXPECT_IMAGE=${EXPECT_IMAGE:-}
fail() { echo "SMOKE FAIL: $*" >&2; exit 1; }
field() { python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2" 2>/dev/null || true; }

# Retry: right after a rollout the Service may still route to a terminating old pod.
ok=""
for attempt in $(seq 1 "${SMOKE_ATTEMPTS:-12}"); do
  health=$(curl -s --max-time 5 "$API/health" || true)
  version=$(field "$health" model_version)
  image=$(field "$health" image)
  if [ "$(field "$health" status)" = ok ] && { [ -z "$EXPECTED" ] || [ "$version" = "$EXPECTED" ]; } \
     && { [ -z "$EXPECT_IMAGE" ] || [ "$image" = "$EXPECT_IMAGE" ]; }; then
    ok=1; break
  fi
  echo "attempt $attempt: /health -> ${health:-no answer} (want version ${EXPECTED:-any}, image ${EXPECT_IMAGE:-any})"
  sleep 5
done
[ -n "$ok" ] || fail "/health not ok, or wrong model version / image"
echo "/health: $health"

text="A warm acoustic folk song with gentle fingerpicked guitar, soft male vocals and a slow steady rhythm that feels calm."
# Retries: after the rollout an old pod may still be shutting down (connection refused). A real error
# (500, wrong shape, no 422) still fails after the retries.
RETRY=(--retry 5 --retry-delay 2 --retry-all-errors)
pred=$(curl -sf "${RETRY[@]}" --max-time 10 -X POST "$API/predict" -H 'Content-Type: application/json' \
  -d "{\"text\": \"$text\"}") || fail "/predict did not answer 200"
python3 - "$pred" <<'PY' || fail "/predict answer has the wrong shape: $pred"
import json, sys
r = json.loads(sys.argv[1])
assert 0.0 <= float(r["p_ai"]) <= 1.0 and r["label"] in ("human", "ai") and r["model_version"] and r["request_id"]
PY
echo "/predict: $pred"

code=$(curl -s "${RETRY[@]}" -o /dev/null -w '%{http_code}' --max-time 10 -X POST "$API/predict" \
  -H 'Content-Type: application/json' -d '{"text": "too short"}')
[ "$code" = 422 ] || fail "/predict with a short text gave $code, want 422 (insufficient_text)"

echo "SMOKE OK: model_version=$version image=$image"
