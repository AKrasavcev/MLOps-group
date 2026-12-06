#!/usr/bin/env bash
# Load test of the deployed API (T2.9): Locust + HPA samples -> loadtest/results/<UTC>/summary.md
#   bash loadtest/run.sh                      # make loadtest
#   RPS_SCALE=150 HOLD=180 bash loadtest/run.sh
#   LT_PATH=/health bash loadtest/run.sh      # dry run of the tooling (no /predict needed)
# Run 1 "nfr03": 50 RPS for HOLD s  -> NFR-03 (p95 < 150 ms).
# Run 2 "scale": RPS_SCALE for HOLD s -> NFR-05 (HPA scales out to >= 3 pods).
# Then COOLDOWN s without load, still sampling the HPA, to show the scale-down.
# Exit 1 if an NFR fails (the results are written anyway).
set -euo pipefail
cd "$(dirname "$0")/.."

CTX=${KUBE_CONTEXT:-kind-captionguard}
NS=captionguard
HOST=${HOST:-http://localhost:8000}
export LT_PATH=${LT_PATH:-/predict}
RPS_NFR03=${RPS_NFR03:-50}
RPS_SCALE=${RPS_SCALE:-150}
RAMP=${RAMP:-20}
HOLD=${HOLD:-120}
COOLDOWN=${COOLDOWN:-240}
SAMPLE=${SAMPLE:-10}
LOCUST=${LOCUST:-$(command -v locust || echo .venv/bin/locust)}
k() { kubectl --context "$CTX" -n $NS "$@"; }

health=$(curl -sf "$HOST/health") || { echo "API not healthy at $HOST/health (make deploy first)" >&2; exit 1; }
out=loadtest/results/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$out"
echo "results -> $out"

# HPA sampler in the background; the current phase name is read from a file.
echo idle > "$out/.phase"
echo "time,phase,current,desired,cpu" > "$out/hpa.csv"
(
  while true; do
    s=$(k get hpa captionguard-api -o jsonpath='{.status.currentReplicas},{.status.desiredReplicas},{.status.currentMetrics[0].resource.current.averageUtilization}' 2>/dev/null || echo ",,")
    echo "$(date -u +%H:%M:%S),$(cat "$out/.phase"),${s%,*},${s##*,}%" >> "$out/hpa.csv"
    sleep "$SAMPLE"
  done
) &
sampler=$!
trap 'kill $sampler 2>/dev/null || true; rm -f "$out/.phase"' EXIT

run() {  # name rps
  echo "$1" > "$out/.phase"
  echo "== $1: $2 RPS, ramp $RAMP s, hold $HOLD s"
  LT_RPS=$2 LT_RAMP=$RAMP LT_HOLD=$HOLD "$LOCUST" -f loadtest/locustfile.py --headless -H "$HOST" \
    --csv "$out/$1" --html "$out/$1_report.html" --only-summary --exit-code-on-error 0 2>&1 | tail -n 15
}
run nfr03 "$RPS_NFR03"
run scale "$RPS_SCALE"
echo cooldown > "$out/.phase"
echo "== cooldown $COOLDOWN s (HPA scale-down)"
sleep "$COOLDOWN"

k describe hpa captionguard-api > "$out/hpa-events.txt"
python3 - "$out" "$health" <<PY
import json, subprocess, sys
out, health = sys.argv[1], json.loads(sys.argv[2])
hpa = subprocess.run("kubectl --context $CTX -n $NS get hpa captionguard-api -o jsonpath='{.spec.minReplicas}-{.spec.maxReplicas} pods, CPU target {.spec.metrics[0].resource.target.averageUtilization}%'",
                     shell=True, capture_output=True, text=True).stdout
json.dump({"host": "$HOST", "path": "$LT_PATH", "image": health.get("image"), "model_version": health.get("model_version"),
           "git": health.get("git_commit", "")[:12], "hpa": hpa, "sample_s": $SAMPLE,
           "locust": subprocess.run(["$LOCUST", "--version"], capture_output=True, text=True).stdout.split()[1],
           "runs": [{"name": "nfr03", "rps": $RPS_NFR03, "hold": $HOLD}, {"name": "scale", "rps": $RPS_SCALE, "hold": $HOLD}]},
          open(f"{out}/meta.json", "w"), indent=2)
PY
"${PYTHON:-.venv/bin/python}" loadtest/summary.py "$out"
