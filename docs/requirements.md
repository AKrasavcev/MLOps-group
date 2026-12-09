# CaptionGuard — requirements

Living document: change it in the same PR as the test or feature it describes. Every important NFR has a test or a
measurement, and the evidence is stored in the repo, in CI logs or in MLflow (see the [traceability matrix](#4-traceability-matrix)).

| Version | Date | Change |
|---|---|---|
| 1.0 | 2026-11 | Problem, stakeholders, scope, NFR-01…NFR-10 with KPIs (project spec, before implementation) |
| 1.1 | 2026-12 | Day-1 check: v1 meets the 0.90 / 0.05 gates, so the KPIs stay as they are |
| 1.2 | 2026-12-08 | Functional requirements FR-01…FR-10; traceability matrix with evidence and status; NFR-02 per-slice gap recorded; NFR-03 re-measured with the prediction store |
| 1.3 | 2026-12-09 | Matrix filled from the prod runs (`docs/evidence/runs.txt`): NFR-03, -04, -06, -10 and FR-08, FR-09 met on prod; NFR-02 short-text slice accepted as a known limitation |

## 1. Problem

Text-to-music models are trained on (music, caption) pairs. LLM-written "pseudo captions" get mixed into these
datasets and into music catalogues, which lowers data quality and trust. **CaptionGuard** flags English music
descriptions that are likely **AI-written**, so a human curator reviews them before they enter a training set or a
catalogue. It flags for review; it never deletes or penalises anything by itself.

## 2. Stakeholders

| Stakeholder | Interest |
|---|---|
| Dataset curators (primary users) | Filter caption datasets before training |
| Catalogue / platform operators | Label or review AI-written descriptions |
| Human writers and musicians | Must not be falsely accused: **false positives are the main harm** |
| ML platform team (us) | Operate, monitor, retrain, roll back |

**In scope:** binary `human` / `ai` for one English music description of ≥ 15 words; online and batch API; reviewer
feedback; drift monitoring; retraining with human approval.
**Out of scope:** audio, lyrics, non-English text, naming the generator, automatic deletion or penalties.

## 3. Requirements

### Functional

| ID | Requirement |
|---|---|
| FR-01 | `POST /predict` `{"text"}` returns `label` (`human`/`ai`), `p_ai`, `model_version`, `request_id` |
| FR-02 | `POST /predict/batch` takes 1–256 texts and returns one result per text, in order |
| FR-03 | Texts under 15 words are rejected with `422 {"error": "insufficient_text"}` (same rule as training) |
| FR-04 | `POST /feedback` `{"request_id", "true_label"}` stores the curator's label: `204`; unknown id `404`; bad label `422` |
| FR-05 | `GET /health` reports whether the model is loaded, its version and the image; `503` while no model is loaded |
| FR-06 | `GET /metrics` exposes request count, latency, label counts, `p_ai`, input length, model info, live accuracy and drift share |
| FR-07 | The model is loaded by the MLflow alias `champion`; the served version is pinned per rollout |
| FR-08 | Retraining (`retrain.yml`) trains, runs the quality gate, registers `@candidate` and waits for human approval before promotion |
| FR-09 | Rollback in two ways: MLflow alias back to `@previous`, and `kubectl rollout undo` |
| FR-10 | A drift check compares recent traffic with the training data and publishes the drift share and an HTML report |

### Non-functional

| ID | Requirement | KPI |
|---|---|---|
| NFR-01 | Detection quality | F1(ai) ≥ 0.90 on the LP-MC test split, and ≥ length-only baseline F1 + 0.10 |
| NFR-02 | Protect human writers | FPR on human text ≤ 0.05, also per slice (text length, source) |
| NFR-03 | Latency | p95 < 150 ms for single requests at 50 RPS, errors ≤ 1 % |
| NFR-04 | Availability / self-recovery | A killed pod → the service recovers in < 30 s |
| NFR-05 | Scalability | The HPA scales out to ≥ 3 pods under load |
| NFR-06 | Drift detection | S4 (new human writers) is detected within 500 requests |
| NFR-07 | Reproducibility | Re-training from the DVC data reproduces the metrics within ± 0.01 |
| NFR-08 | Security | 0 fixable HIGH/CRITICAL CVEs; no secrets in git; non-root, read-only containers; ≥ 1 policy |
| NFR-09 | Data legality | Every dataset has a source and a license in `data/MANIFEST.yaml` |
| NFR-10 | Recoverability | Rollback in < 2 min |

Data rules behind NFR-01/02/09 (checked by the data contract tests): split by clip (`ytid`) never by row; never use
`caption_attribute_prediction`; one AI caption per clip (balanced); drop texts < 15 words; drift sets are never trained
on, except `s4_sdd_train` in the S4 retrain.

## 4. Traceability matrix

Status: **met** = test passes and evidence is stored; **partly** = met with a recorded gap; **open** = no evidence yet.

| ID | Test / measurement | Evidence | Measured | Status |
|---|---|---|---|---|
| NFR-01 | `tests/model/test_gates.py` (gate logic + committed metrics pass); `python -m captionguard.gate` in CD and `retrain.yml` | `metrics/metrics.json`; MLflow run `4a0f5344…`; CI run log | F1(ai) **0.991**; baseline F1 0.659 (+0.33) | met |
| NFR-02 | `tests/model/test_gates.py` (overall FPR); `tests/model/test_metrics.py` (FPR counts humans only, length buckets); slices logged by `evaluate.py` | `metrics.json` keys `fpr_by_len.*`, `fpr_by_source.*`; MLflow | overall **0.017**; 30–49 words 0.019; 50+ 0.002; **15–29 words 0.112** (n = 187) | partly: the gate checks overall FPR only; v1 misses the short-text slice (the S4 retrain reaches 0.027). Accepted for `team-final` as a known limitation (model card §7) |
| NFR-03 | `make loadtest` / Actions → **Load test** (Locust, 50 RPS × 120 s) | `loadtest/results/20261209T154918Z/`; run [48341059401](https://github.com/AKrasavcev/MLOps-group/actions/runs/48341059401); earlier runs `20261208T174016Z`, `20261208T210554Z` | p95 **130 ms**, p50 68 ms, errors 0 % (6,522 requests, prod). Was 110 ms without the prediction store and 190 ms with synchronous inserts; fixed by the background writer (#16) | met |
| NFR-04 | `tests/e2e/test_cluster.py::test_killed_pod_is_replaced_within_30_seconds` (force-deletes a pod under traffic), Actions → **E2E** | `docs/evidence/e2e-v1.log`, `e2e-retrained.log`; runs [48327689630](https://github.com/AKrasavcev/MLOps-group/actions/runs/48327689630), [48339956403](https://github.com/AKrasavcev/MLOps-group/actions/runs/48339956403) | back to 2 ready pods after **9 s** and 11 s, 0 failed requests (prod) | met |
| NFR-05 | `make loadtest` / Actions → **Load test** (150 RPS phase) | `loadtest/results/*/summary.md`, `hpa-events.txt`; `docs/evidence/screenshots/grafana-load.png` | 2 → **5** pods in all three runs, 0 errors | met |
| NFR-06 | `tests/e2e/test_cluster.py::test_s4_fires_the_alerts` (S1, then S4 replay + drift check), Actions → **E2E**; `tests/test_drift_monitoring.py` | `docs/evidence/e2e-v1.log`; `screenshots/grafana-alerts-s4.png`; `drift_report_s4.html` (Evidently); MLflow experiment `captionguard-drift` | S4 detected after **262** requests: DataDrift (share 0.67) + LowLiveAccuracy (0.649) fire 96 s after the drift check. After the S4 retrain: accuracy 0.954, only DataDrift | met (DataDrift also fires on ~26 % of random 500-text windows of normal test traffic, see section 5) |
| NFR-07 | `make reproduce` (`captionguard.reproduce`, ± 0.01); `tests/model/test_reproduce.py` | MLflow runs `b2e6f1a2…` (PR #3) and `4a0f5344…` (registered v4); S4 retrains `d30baf73…` (v3) and `1e351cf7…` (v5, prod retrain) | identical metrics in both pairs (v1: F1 0.990797, FPR 0.016819; v1 + S4: F1 0.9886, FPR 0.0053) | met (manual run; CI has no DVC remote access) |
| NFR-08 | CI: Trivy image (fail on fixable HIGH/CRITICAL), Trivy config, gitleaks, manifest render; non-root user in `docker/Dockerfile.api`, `securityContext` in `k8s/api/*.yaml` | CI run logs (green on `master`); NetworkPolicies in `k8s/api/networkpolicy.yaml`, `k8s/platform/templates/networkpolicy.yaml` | 0 fixable HIGH/CRITICAL; UID 10001; read-only root FS; default-deny ingress | met |
| NFR-09 | `tests/data/test_contracts.py::test_manifest_has_license_for_every_dataset` (+ negative test) | `data/MANIFEST.yaml` | 4 datasets, each with license and source; 2 marked `license_verified: false` (MSD assumed MIT, drift replay only; Song Describer license from upstream) | met |
| NFR-10 | Actions → **Rollback** (`undo` twice, then `alias`); CD auto-rollback | `docs/evidence/rollback-*.log`; runs [48331158769](https://github.com/AKrasavcev/MLOps-group/actions/runs/48331158769), [48331287873](https://github.com/AKrasavcev/MLOps-group/actions/runs/48331287873), [48340824309](https://github.com/AKrasavcev/MLOps-group/actions/runs/48340824309); CD run [48126515554](https://github.com/AKrasavcev/MLOps-group/actions/runs/48126515554) | whole job **28 s** (undo), 48 s (alias, back to v4), 72 s (CD auto-rollback after a failed smoke test) | met |

| ID | Test | Evidence |
|---|---|---|
| FR-01, FR-02 | `tests/api/test_app.py::test_predict`, `test_batch_keeps_order_and_ids_are_unique`, `test_bad_batch_is_rejected` | CI; `scripts/smoke_test.sh` in every CD run |
| FR-03 | `tests/api/test_app.py::test_14_words_is_rejected`; `tests/data/test_contracts.py::test_params_min_words_matches_api_rule` | CI |
| FR-04 | `tests/api/test_feedback.py::test_bad_true_label_is_422`, `test_unknown_request_id_is_404`, `test_live_accuracy_window` (needs `TEST_DATABASE_URL`) | local run against Postgres |
| FR-05 | `tests/api/test_app.py::test_health_shows_version`, `test_no_model_means_503` | CI; smoke test checks the version |
| FR-06 | `tests/api/test_feedback.py::test_metrics_count_requests_and_labels`; `tests/test_monitoring.py` (every alert has a runbook section, dashboard is valid) | Grafana dashboard **CaptionGuard** |
| FR-07 | `tests/model/test_register.py` (aliases, `--if-new`) | CD summary; MLflow registry `captionguard` |
| FR-08 | `tests/model/test_register.py::test_promote_candidate_moves_old_champion_to_previous`; `tests/test_params_edit.py` | Retrain run [48332503798](https://github.com/AKrasavcev/MLOps-group/actions/runs/48332503798) on prod: gate passed, v5 `@candidate`, approved, promoted, smoke OK (`docs/evidence/retrain.log`, `screenshots/retrain-candidate.png`, `mlflow-aliases.png`). Attempt 1 stopped with 403 (`retrain-attempt1.log`), fixed by #19 |
| FR-09 | `tests/model/test_register.py::test_rollback_and_undo` | CD run 48126515554 (automatic rollback); Rollback runs `undo` and `alias` on prod (`docs/evidence/rollback-*.log`) |
| FR-10 | `tests/test_drift_monitoring.py` | MLflow experiment `captionguard-drift` |

Data contract tests (`tests/data/test_contracts.py`, `tests/data/test_drift.py`) check the schema, minimum length,
no clip overlap between train and test, the excluded column, class balance, a deterministic `prepare`, that Song
Describer is split by track, and that only `s4_sdd_train` may be trained on (`tests/model/test_train.py`).

## 5. Known limitations at `team-final`

- NFR-02: the 15–29-word slice has FPR 0.112 for v1. The gate checks the overall FPR only. Next step: a per-slice gate.
- DataDrift is too sensitive for real traffic: on 500 random texts of the normal LP-MC test split it fires about 26 %
  of the time (0.3 % on training texts), because the test split already differs slightly in length. The replays use
  fixed samples, so the E2E test and the demo are repeatable. Next step: a reference from held-out data, or a stricter
  threshold.
- After an S4 retrain, DataDrift keeps firing: the reference is the LP-MC training text (runbook, DataDrift).
- Lineage: MLflow v4 was registered from a working copy with uncommitted changes (`git_commit` ends in `-dirty`).
