# Runbook

Dashboard: Grafana → **CaptionGuard**. Commands run on the prod host; the kubectl context is `kind-captionguard`.

## HighLatency

**Symptom:** p95 of `/predict` is above 300 ms for 5 minutes.

**Diagnosis**
1. Dashboard: did requests per second go up? Did the API pods scale out?
2. `kubectl -n captionguard get hpa,pods` and `kubectl -n captionguard top pods`
3. Pods already at the maximum (5)? Then the load is higher than the cluster can serve.
4. Normal load but slow? Postgres is not the cause: predictions are saved by a background thread, so `/predict`
   never waits for it. If Postgres is down or too slow, predictions are dropped instead and
   `captionguard_store_errors_total` goes up (and `/feedback` answers 503).

**Action**
- Load too high: raise `maxReplicas` in `k8s/api/hpa.yaml` (check the ResourceQuota) or slow the client down.
- Postgres slow or down: `kubectl -n captionguard rollout restart deployment/postgres`
- Started right after a deploy: [roll back](#rollback).

## HighErrorRate

**Symptom:** more than 1 % of requests end in a 5xx for 5 minutes.

**Diagnosis**
1. `kubectl -n captionguard get pods`
2. `kubectl -n captionguard logs -l app=captionguard-api --tail=100`
3. Only `/feedback` fails with 503: Postgres is unavailable. `/predict` keeps working.
4. `/predict` fails with 503: the model is not loaded. `curl -s localhost:8000/health` shows the error.

**Action**
- Started right after a deploy or a promotion: [roll back](#rollback).
- MLflow or Postgres down: restart it with `kubectl -n captionguard rollout restart deployment/<name>`, then check `/health`.

## LowLiveAccuracy

**Symptom:** accuracy on the last 200 labelled predictions of the served model is below 85 %.
It is unknown (no alert) below 50 labels.

**Diagnosis**
1. Dashboard: which label is predicted more than usual?
2. See which kind of mistake it is:
   ```bash
   kubectl -n captionguard exec deploy/postgres -- psql -U mlflow -d captionguard -c \
     "SELECT model_version, true_label, label, count(*) FROM predictions WHERE true_label IS NOT NULL GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
   ```
3. Many `human` texts predicted as `ai` is the worst case: real writers are accused. This is drift scenario S4
   (a new human source, Song Describer).

**Action**
- Right after a promotion: [roll back](#rollback) the model.
- New human source (S4): retrain. Actions → **Retrain** → `extra_sets: s4_sdd_train`. Compare candidate and champion
  in the run summary, then approve the `production` environment.
- The new model starts with an empty window, so the alert clears after the rollout. Keep sending feedback to confirm.

## DataDrift

**Symptom:** more than 50 % of the monitored features drifted away from the training data.

**Diagnosis**
1. MLflow → experiment `captionguard-drift` → newest run → `drift_report.html`: which features drifted?
2. Check live accuracy on the dashboard.

**Action**
- Accuracy holds (S2, new music; S3, a new AI generator): **do not retrain**.
- Accuracy drops too: follow [LowLiveAccuracy](#lowliveaccuracy).
- No labels yet: ask the curators to label about 50 recent predictions, then decide.
- DataDrift alone on normal traffic can be a false alarm: on random 500-text windows of the LP-MC test split it fires
  about 26 % of the time. Check accuracy before acting; it only matters together with LowLiveAccuracy.
- After an S4 retrain, DataDrift **keeps firing** while S4 traffic continues: the reference is the LP-MC training text,
  and a retrain changes the model, not the reference. This is expected; LowLiveAccuracy is the alert the retrain fixes.
  The alert clears once the last 500 texts look like LP-MC again.

## Rollback

Actions → **Rollback** → Run workflow:

| What is broken | `method` |
|---|---|
| The model | `alias`: `@champion` goes back to `@previous`, pods restart on it |
| The code or image | `undo`: `kubectl rollout undo` |

By hand on the prod host: `make rollback ARGS=--alias` or `make rollback ARGS=--undo`. Both end with the smoke test.

## Pod killed

Kubernetes starts a new pod by itself, and the second replica keeps serving. Check with
`kubectl -n captionguard get pods -w`. If the new pod does not become ready, look at its logs: it needs MLflow to
download the model.

## Prod host down

1. Start the host and Docker, then run `make up` (safe to repeat).
2. `kubectl get pods -A`: wait until everything runs, then `make smoke`.
3. Cluster lost: `make up`, `make restore`, `make deploy`.
