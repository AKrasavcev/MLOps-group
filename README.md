# CaptionGuard (MLOps group project)

Flags English music descriptions that are likely AI-written, so a curator reviews them before they enter a training
set or a catalogue. Ports: [table below](#local-cluster-kind).

## Running from zero

Prerequisites: Docker, [kind](https://kind.sigs.k8s.io/), kubectl, Terraform ≥ 1.6, Python 3, and access to the
DVC remote ([Connecting to the DVC remote](#connecting-to-the-dvc-remote)).

```bash
make up                                   # 1. kind cluster + MLflow + Postgres + Prometheus/Grafana (~3 min)
python -m venv .venv && source .venv/bin/activate
make install                              # 2. dev dependencies + the captionguard package
dvc pull                                  # 3. data from the DVC remote
eval "$(bash scripts/mlflow-env.sh)"      # 4. log to this cluster's MLflow (user mlops-ci)
make train                                # 5. train + evaluate -> one MLflow run, metrics/metrics.json
make gate                                 # 6. quality gate (exit 1 = red)
python -m captionguard.register register --promote   # 7. first model version -> @champion
make deploy                               # 8. build the API image, deploy it pinned to @champion
make smoke                                # 9. /health and /predict on http://localhost:8000
```

`make deploy` fails while MLflow has no `@champion`, so steps 2–7 are needed on a fresh cluster. If a backup
exists, `make restore` after step 1 brings back the runs and the registry instead
([MLflow backup](#mlflow-backup-prod)). Each step is explained in the sections below.

### Without access to our DVC remote

The DVC remote (`pain-dvc`) and the prod tailnet are for the team only. Anyone else rebuilds the data from the
public sources instead: every dataset is pinned to a Hugging Face revision in [data/MANIFEST.yaml](data/MANIFEST.yaml)
and every split and sample is seeded, so `dvc repro` produces the same files.

1. Make a free Hugging Face account and accept the terms of the gated
   [LP-MusicCaps-MSD](https://huggingface.co/datasets/seungheondoh/LP-MusicCaps-MSD) dataset (drift set S2).
   Create a read token (a fine-grained one also needs *Read access to contents of all public gated repos you can
   access*). The other datasets need no login.
2. Point DVC at a local folder instead of `pain-dvc`, so `dvc push` and `dvc pull` stay on your machine:
   ```bash
   mkdir -p ~/dvc-store
   dvc remote add --local mine ~/dvc-store && dvc remote default --local mine   # .dvc/config.local, git-ignored
   ```
3. In [Running from zero](#running-from-zero), replace step 3 (`dvc pull`) with:
   ```bash
   export HF_TOKEN=hf_...          # your token, never in the repo
   make data                       # download from Hugging Face + build data/processed/ and data/drift/
   git status dvc.lock             # unchanged = your files have the same hashes as ours
   ```
   All other steps are the same. `make up` gives you your own MLflow at http://localhost:5000, and step 4 logs to it.
   `make reproduce` checks that your trained model matches the committed `metrics/metrics.json` (±0.01).

What does not work without the team setup:

| Part | Why | What you can do |
|---|---|---|
| `dvc pull` / `dvc push` to `pain-dvc` | team key + tailnet | `make data` (above) |
| Prod MLflow and Grafana URLs (`*.ts.net`) | team tailnet | your own at localhost:5000 / :3000 after `make up` |
| CD, Rollback, Retrain, E2E, Load test workflows | need a self-hosted runner labelled `prod` with the cluster and DVC data | the same steps by hand: `make deploy`, `make rollback`, `make retrain`, `make e2e`, `make loadtest` |
| CI | works in a fork (GitHub-hosted runners, committed fixture data, no DVC) | push to your fork; the GHCR push goes to your own account |

| Document | |
|---|---|
| Report (≤ 4 pages) | [docs/report.pdf](docs/report.pdf) (source: [docs/report.html](docs/report.html)) |
| Requirements + traceability matrix | [docs/requirements.md](docs/requirements.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| Runbook | [docs/runbook.md](docs/runbook.md) |
| Model card + EU AI Act | [docs/model_card.md](docs/model_card.md) |
| Evidence from prod (runs, logs, screenshots) | [docs/evidence/](docs/evidence/) ([runs.txt](docs/evidence/runs.txt)) |

## Demo: where each part is shown

Live on the prod machine (15 min + 5 min questions). Fallback if prod is down: the screenshots, logs and Evidently
report in [docs/evidence/](docs/evidence/). MLflow and Grafana are reachable on the team tailnet; the API and
Prometheus only on the prod host.

| # | Step | Where | What to show |
|---|---|---|---|
| 1 | Problem and NFRs (2 min) | [docs/requirements.md](docs/requirements.md) | problem, stakeholders, NFR table with KPIs |
| 2 | Architecture (2 min) | [docs/architecture.md](docs/architecture.md); prod terminal | diagram, then `kubectl -n captionguard get pods,hpa` to show it is what runs |
| 3 | Data and training | prod terminal; MLflow https://aigm-a.tail0d18c6.ts.net | `dvc dag`; experiment runs with params, metrics and lineage tags; Models → `captionguard` with aliases |
| 4 | Quality gate, green and red | prod terminal | `python -m captionguard.gate` (green); `git show origin/demo/red-gate:metrics/metrics.json > /tmp/weak.json && python -m captionguard.gate --metrics /tmp/weak.json` (red) |
| 5 | Live `/predict` | API http://localhost:8000 on prod (namespace `captionguard`) | `curl` a human and an AI caption; `/health` shows the model version and image |
| 6 | Monitoring | Grafana https://aigm-a.tail0d18c6.ts.net:8443, dashboard *CaptionGuard* | latency, errors, throughput, live accuracy, drift share, model version |
| 7 | Drift: S2, S3, S4 | prod terminal; Grafana; MLflow experiment `captionguard-drift` | `make replay S=s2`, `s3`, `s4` and `make drift`; alerts on the dashboard; Evidently report; [runbook](docs/runbook.md) |
| 8 | Retrain with approval | GitHub Actions → **Retrain**; MLflow Models | run with `s4_sdd_train`, approve the `production` environment, aliases move; `make replay S=s4` again |
| 9 | Rollback | GitHub Actions → **Rollback** | `method=alias`: back to the previous model, smoke test in the log |
| 10 | CI/CD, security, scaling | GitHub Actions → **CI**, **CD**, **Load test**; [loadtest/results/](loadtest/results/) | Trivy and gitleaks steps, CD with gate and smoke test, HPA 2 → 5 pods |
| 11 | Governance | [docs/model_card.md](docs/model_card.md); [traceability matrix](docs/requirements.md#4-traceability-matrix) | EU AI Act section, one NFR row from requirement to evidence |


## Local cluster (kind)

The cluster is defined in Terraform ([terraform/](terraform/)). Every machine (prod and dev)
creates it the same way.

Prerequisites: Docker, [kind](https://kind.sigs.k8s.io/), kubectl, Terraform ≥ 1.6.

```bash
make up      # cluster + platform + monitoring from zero (idempotent, safe to re-run; ~3 min)
make down    # make backup, then delete the cluster and all its data (MLflow runs, DBs); passwords are kept
make destroy # make down + forget the passwords (next make up generates new ones)
```

`make up` switches kubectl to the context `kind-captionguard`.

Host ports (bound to `127.0.0.1` only):

| Service | URL | NodePort |
|---|---|---|
| CaptionGuard API | http://localhost:8000 | 30800 |
| MLflow | http://localhost:5000 | 30500 |
| Grafana | http://localhost:3000 | 30300 |

Terraform state (`terraform/terraform.tfstate`) and the generated kubeconfig
(`terraform/captionguard-config`) stay on your machine and are git-ignored.
The state holds the generated passwords, so never commit or share it.

### Platform (namespace `captionguard`)

`make up` also builds the MLflow image ([docker/Dockerfile.mlflow](docker/Dockerfile.mlflow)),
loads it into kind and installs the Helm chart [k8s/platform/](k8s/platform/):

| Component | What it is |
|---|---|
| `postgres` | PostgreSQL 17, ClusterIP only. Databases: `mlflow` (tracking/registry), `mlflow_auth` (MLflow users), `captionguard` (prediction store, own login) |
| `mlflow` | MLflow 3.18 with basic-auth, artifacts on a PVC, served via the tracking server |
| `captionguard-quota` | ResourceQuota: every pod in the namespace must set CPU/memory requests and limits |
| NetworkPolicies | `default-deny-ingress` for the whole namespace; MLflow :5000 open (basic-auth guards it); Postgres :5432 only from MLflow, the API and pods labelled `captionguard/db-access: "true"` ([networkpolicy.yaml](k8s/platform/templates/networkpolicy.yaml)) |

All passwords are generated by Terraform (`random_password`) and exist only in the
Terraform state and in these Kubernetes Secrets:

| Secret | Used by |
|---|---|
| `mlflow-client` | training Jobs, API, CI: `MLFLOW_TRACKING_URI/USERNAME/PASSWORD` (machine user `mlops-ci`) |
| `captionguard-db` | API prediction store: `POSTGRES_*`, `DATABASE_URL` |
| `mlflow-auth` | MLflow server (admin login, auth config) |
| `mlflow-db` | Postgres + MLflow backend store |

MLflow login:

```bash
eval "$(bash scripts/mlflow-env.sh)"   # terminal: exports MLFLOW_TRACKING_* (user mlops-ci)
bash scripts/mlflow-env.sh --admin     # browser login for http://localhost:5000
```

Notes:
- Postgres creates the `mlflow_auth` and `captionguard` databases only on a fresh volume.
  If you change a password in Terraform, run `make down && make up`.
- MLflow users should not change their password in the UI. The next platform update resets it
  to the Terraform one. To give someone a new password, run
  `terraform -chdir=terraform apply -replace='random_password.mlflow_user["user1"]'`,
  then send them the new login again.
- Do not interrupt `make up`. A killed apply can leave an empty `terraform.tfstate`.
  To recover: `cp terraform/terraform.tfstate.backup terraform/terraform.tfstate`,
  delete `terraform/.terraform.tfstate.lock.info`, then `make down && make up`.

### Prod on the tailnet

Prod (`aigm-a`) publishes MLflow and Grafana to the tailnet only, over HTTPS, with
`tailscale serve`. The kind ports stay on `127.0.0.1`.

| Service | Tailnet URL |
|---|---|
| MLflow | https://aigm-a.tail0d18c6.ts.net |
| Grafana | https://aigm-a.tail0d18c6.ts.net:8443 |

Setup on prod. This is done once; the serve config survives reboots.

1. Run `sudo tailscale set --operator=$USER`, then `make tailnet`.
2. Create `terraform/terraform.tfvars` (git-ignored), then run `make up`:
   ```hcl
   mlflow_extra_allowed_hosts = ["aigm-a.tail0d18c6.ts.net", "aigm-a.tail0d18c6.ts.net:443"]
   mlflow_extra_cors_origins  = ["https://aigm-a.tail0d18c6.ts.net"]   # else the UI's POSTs get 403
   mlflow_users               = ["user1", "user2"]   # one MLflow login per teammate
   ```

Each teammate gets their own MLflow login; nobody shares `mlops-ci`. Terraform generates
the passwords. The prod owner prints a teammate's login and sends it to them privately:

```bash
MLFLOW_HOST_URI=https://aigm-a.tail0d18c6.ts.net bash scripts/mlflow-env.sh --user user1
```

The teammate puts those three `export` lines in their shell (not in the repo). Removing a
name from `mlflow_users` does not delete the login. Delete it as admin in the MLflow UI.

### Self-hosted runner (prod only)

Only prod runs a self-hosted GitHub Actions runner, with label `prod`. It is the only runner
that can reach the kind cluster, prod MLflow and the DVC remote.

- It runs as the user `ghrunner`, which has no sudo. That user is in the `docker` group,
  because jobs build images and run `kind load`. The `docker` group is root-equivalent,
  but the runner still has no access to your home directory or keys.
- It uses its own SSH key for `pain-dvc` (`~ghrunner/.ssh/pain_dvc`). Its `~/.ssh/config`
  sets the user and key, so `dvc pull/push` works in a fresh checkout.
- Jobs get a fresh kubeconfig from `kind get kubeconfig` in
  [.github/actions/runner-env](.github/actions/runner-env/action.yml). It keeps working
  after `make down && make up`.
- Self-hosted jobs run only on `push` to the default branch and `workflow_dispatch`, never on
  `pull_request`. Runs from outside contributors need approval.

Setup (once, as your own user; needs `gh` logged in as a repo admin, and sudo):

```bash
bash scripts/setup_runner.sh
```

The script prints the runner's public key. Add it to `dvc@pain-dvc:~/.ssh/authorized_keys`.
Then run the **Runner check** workflow (Actions tab, or `gh workflow run runner-check.yml`).
It checks the cluster, the MLflow login and `dvc status -c`, and fails if the runner user can sudo.

Service: `sudo systemctl status 'actions.runner.AKrasavcev-MLOps-group.*'`.

### MLflow backup (prod)

All MLflow state lives on two PVCs inside the kind node: the Postgres volume (databases
`mlflow` and `captionguard`) and the MLflow artifacts volume (model files). Deleting the
cluster deletes them. [scripts/mlflow_backup.sh](scripts/mlflow_backup.sh) copies them to
the host, and optionally to the DVC LXC:

```bash
make backup                                   # -> ~/captionguard-backups/<UTC timestamp>/
BACKUP_REMOTE=pain-dvc:mlflow-backups make backup   # + offsite copy (tar over ssh, home of user dvc)
make restore                                  # newest backup into the running cluster, after `make up`
make restore B=~/captionguard-backups/<UTC>   # a specific backup
```

- A backup has `mlflow.dump` and `captionguard.dump` (`pg_dump -Fc`), `artifacts.tar.gz`,
  `INFO` (images, git commit) and `SHA256SUMS`. The newest `BACKUP_KEEP` (default 7) are
  kept locally and offsite. A half-written backup is deleted.
- `make down` runs `make backup` first and stops if it fails. Use `SKIP_BACKUP=1 make down`
  if the cluster is already broken.
- An MLflow with no runs (e.g. right after `make up`) is not backed up, so an empty backup never
  becomes the newest one that `make restore` picks. `FORCE=1 make backup` backs it up anyway.
- The `mlflow_auth` database and the Postgres roles are **not** backed up. Logins come from
  the Terraform passwords, and `make up` recreates the MLflow users. After `make destroy`
  everyone gets new passwords, but the restored runs and registry are unchanged.
- Restore checks the checksums and asks first (`FORCE=1` skips the question). Then it unpacks
  the artifacts, stops MLflow, runs `pg_restore --clean` for both databases and starts MLflow.
  Restore into the same MLflow image version as in `INFO`.
- An offsite copy that fails only prints a warning. The local backup is still made.

### Monitoring (namespace `monitoring`)

`make up` also installs two pinned Helm charts ([terraform/monitoring.tf](terraform/monitoring.tf),
values in [k8s/monitoring/](k8s/monitoring/)):

| Chart | Version | What for |
|---|---|---|
| `metrics-server` (kube-system) | 3.14.0 | `kubectl top`, HPA |
| `kube-prometheus-stack` | 94.2.2 | Prometheus, Alertmanager, Grafana, node-exporter, kube-state-metrics |

Grafana: http://localhost:3000, user `admin`, password:

```bash
kubectl -n monitoring get secret kube-prometheus-stack-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo
```

Prometheus and Alertmanager are not exposed on the host. Open them with a port-forward:

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090
kubectl -n monitoring port-forward svc/kube-prometheus-stack-alertmanager 9093
```

How to plug our own monitoring in (no change to the stack needed):
- **ServiceMonitor / PodMonitor / PrometheusRule** in any namespace (e.g. `captionguard`)
  is picked up automatically, with no release label needed.
- **Grafana dashboards**: a ConfigMap in any namespace with label `grafana_dashboard: "1"`
  holding the dashboard JSON.

The scrape jobs for kube-controller-manager, kube-scheduler, etcd and kube-proxy are disabled.
kind binds those components to `127.0.0.1`, so Prometheus can't reach them, and their
"target down" alerts would fire forever. The `Watchdog` alert always fires on purpose:
it shows that the alert pipeline works.

### API image and deployment (namespace `captionguard`)

```bash
make image    # build captionguard/api:sha-<git sha> (docker/Dockerfile.api), nothing else
make deploy   # build, kind load, deploy k8s/api pinned to the current @champion version, wait for rollout
curl -s localhost:8000/health
```

- Image ([docker/Dockerfile.api](docker/Dockerfile.api), deps in [requirements-api.txt](requirements-api.txt)):
  multi-stage, runs as uid 10001 (non-root), tagged with the git SHA (`-dirty` if `src/` or the image
  files have uncommitted changes), never `latest`. The build context is the repo root, but
  [.dockerignore](.dockerignore) lets in only `pyproject.toml`, `requirements-api.txt` and `src/`.
- Manifests ([k8s/api/](k8s/api/), kustomize): ConfigMap `captionguard-api-config` (`MODEL_URI`, `LOG_LEVEL`),
  Deployment `captionguard-api` (replicas owned by the HPA, RollingUpdate `maxUnavailable: 0`, startup/readiness/liveness
  probes on `/health`), Service `captionguard-api` (:8000, NodePort 30800 → http://localhost:8000).
- Scaling ([hpa.yaml](k8s/api/hpa.yaml)): HPA on CPU, 2–5 pods, target 70 % of the 250m request
  (needs metrics-server). Scales up by at most 2 pods per 30 s and down by 1 pod per minute after 2 min of
  low load. `kubectl -n captionguard get hpa` shows the current state. 5 pods (+1 surge pod during a rollout)
  fit the namespace ResourceQuota together with MLflow and Postgres.
- Network ([networkpolicy.yaml](k8s/api/networkpolicy.yaml)): anyone may call :8000 (host NodePort,
  Prometheus, in-cluster clients). Outbound traffic is limited to DNS, MLflow :5000 and Postgres :5432,
  with no internet access. kindnet (kind ≥ v0.24) enforces the policies.
- Secrets are only referenced, never written here. The platform chart creates them: `mlflow-client`
  (MLflow login, `envFrom`) and `captionguard-db` (`DATABASE_URL` for the prediction store).
- Pod hardening: `runAsNonRoot`, `readOnlyRootFilesystem` (only `/tmp` is writable, an emptyDir where
  MLflow downloads the model), `allowPrivilegeEscalation: false`, all capabilities dropped,
  seccomp `RuntimeDefault`, no service-account token.
- Model version: at startup each pod resolves `@champion` to a version number and loads that version.
  [scripts/deploy_api.sh](scripts/deploy_api.sh) writes the same number into the pod annotation
  `captionguard/model-version`, so after `register promote` / `rollback` a new `make deploy` rolls the pods.
  `/health` shows `model_version`, `image` and `git_commit`.
- CD ([cd.yml](#cd-and-rollback-cdyml-rollbackyml)) reuses the script: `IMAGE=ghcr.io/... SKIP_BUILD=1
  bash scripts/deploy_api.sh` pulls the CI image if it is not local yet, `kind load`s it and deploys it.
- Metrics: `GET /metrics`. `captionguard_live_accuracy` covers the last 200 predictions of the served model version
  that got a true label through `POST /feedback`; it is `NaN` below 50 labels. If Postgres is down, `/predict`
  still works and `captionguard_store_errors_total` goes up.
- Monitoring: `make deploy` also installs the ServiceMonitor, 4 alerts ([alerts.yaml](k8s/api/alerts.yaml)) and the
  Grafana dashboard **CaptionGuard** ([dashboard.json](k8s/api/dashboard.json)). What to do when an alert fires:
  [docs/runbook.md](docs/runbook.md).
- Drift: the CronJob `captionguard-drift` compares the last 500 texts with the training data (Evidently) every 2 minutes.
  Reports are in MLflow, experiment `captionguard-drift`. `make replay S=s1|s2|s3|s4` sends a scenario with true labels,
  `make drift` runs the check right away. The reference ([reference.csv](src/captionguard/monitoring/reference.csv))
  is the DVC stage `reference` (LP-MC train texts); it ships in the image, so a change reaches prod with the next CI build.
- E2E tests: `make e2e` ([tests/e2e](tests/e2e/test_cluster.py)) runs the smoke test, kills a pod (NFR-04) and
  replays S4 until the alerts fire (NFR-06). On prod: Actions → **E2E** → Run workflow. Prod runs:
  [docs/evidence/runs.txt](docs/evidence/runs.txt).

### CI ([.github/workflows/ci.yml](.github/workflows/ci.yml))

Runs on every pull request, on push to `master` and by hand. GitHub-hosted runners only, so PRs from
forks never touch prod.

| Job | What fails it |
|---|---|
| Lint + tests | `ruff`; `pytest`: unit, data-contract and model tests on the committed fixture (incl. a small train and the quality gate on `metrics/metrics.json`); `k8s/api` must render with kustomize |
| Secret scan | `gitleaks` finds a secret anywhere in the git history |
| Config scan | Trivy: a HIGH/CRITICAL misconfiguration in `k8s/` (manifests + Helm chart) or `docker/` |
| API image | Build `docker/Dockerfile.api`, Trivy: a HIGH/CRITICAL CVE that has a fix. On push to `master` only: push `ghcr.io/akrasavcev/captionguard-api:sha-<12 chars of the commit>` (never `latest`) |

- Trivy and gitleaks run as containers pinned by version and digest (`env:` at the top of `ci.yml`);
  GitHub actions are pinned by commit SHA.
- Accepted Trivy findings live in [.trivyignore.yaml](.trivyignore.yaml), each scoped to its file with a reason.
  Currently one false positive (KSV-0109, the Postgres init SQL, which holds no password).
- Run the same checks locally before a PR:
  ```bash
  make lint test
  docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --redact
  docker run --rm -v "$PWD:/repo:ro" -w /repo aquasec/trivy:0.77.0 config --severity HIGH,CRITICAL --ignorefile .trivyignore.yaml k8s
  ```

### CD and rollback ([cd.yml](.github/workflows/cd.yml), [rollback.yml](.github/workflows/rollback.yml))

Both run only on the self-hosted prod runner and only from `master`, one at a time (concurrency group `prod`,
shared with the promote job of [retrain.yml](#retrain-retrainyml)). **CD** starts by itself when CI is green on a push to `master`
(or by hand: Actions → CD → Run workflow):

| Step | What happens | If it fails |
|---|---|---|
| GHCR pull | `docker pull ghcr.io/akrasavcev/captionguard-api:sha-<12>`, the image CI built and scanned for this commit | stop, nothing changed |
| Quality gate | `python -m captionguard.gate` on the committed `metrics/metrics.json` | stop, nothing changed |
| Register | `register --promote --if-new`: the run in `models/run.json` becomes a new version and `@champion` (old champion → `@previous`) **only if that run has no version yet**. A code-only push keeps the aliases, so it never undoes a retrain promotion or a manual rollback | stop |
| Deploy | `scripts/deploy_api.sh`: `kind load`, `kubectl apply -k`, pods pinned to the `@champion` version, wait for the rollout | auto-rollback |
| Smoke test | [scripts/smoke_test.sh](scripts/smoke_test.sh): `/health` ok with the expected model version **and** image; `/predict` with a 20-word text → 200 with `p_ai`/`label`, a short text → 422 | auto-rollback |

Auto-rollback: if this run moved `@champion`, it goes back to the old version; if this run changed the
Deployment, `kubectl rollout undo` goes back to the old revision. Then the smoke test runs again on the old state.
The run stays red, and its summary shows what was rolled back.

**Rollback** (Actions → Rollback → Run workflow, or `gh workflow run rollback.yml -f method=alias`) shows both
ways:

| `method` | What it does |
|---|---|
| `alias` | MLflow `@champion` → `@previous` (or `version`), then the running image is redeployed pinned to it. Running it twice returns to where you started |
| `undo` | `kubectl rollout undo` (or `--to-revision`): previous image and pod template. The pods still load the current `@champion` |
| `both` | alias, then undo |

Same thing locally (needs a Python with mlflow, e.g. the `make install` venv; MLflow login is read from the cluster):

```bash
make smoke V=3                                    # /health ok and serving model version 3
make rollback ARGS=--alias                        # @champion -> @previous, redeploy, smoke
make rollback ARGS="--undo --to-revision 4"       # kubectl rollout undo, smoke
kubectl -n captionguard rollout history deployment/captionguard-api
```

On prod, use the workflow (it is logged and does not run alongside a deploy). Notes:
- The registry Python on the runner is a small venv (`mlflow-skinny` + `pyyaml`, pins from the requirements files)
  in `~ghrunner/.cache/captionguard/`, made once per pin set by [.github/actions/registry-env](.github/actions/registry-env/action.yml).
  The MLflow login is `mlops-ci` from the cluster Secret, masked in the logs.
- The GHCR login uses the job's `GITHUB_TOKEN` (`packages: read`) and a per-job `DOCKER_CONFIG`, so no token is
  left in the runner's home.

### Retrain ([retrain.yml](.github/workflows/retrain.yml))

Retraining on the prod runner. A human approves before anything changes in prod. Start it from Actions → Retrain →
Run workflow, or `gh workflow run retrain.yml -f extra_sets=s4_sdd_train -f reason=LowLiveAccuracy`.
An alert or a script can start it through the API (`repository_dispatch`, needs a token with write access):

```bash
gh api repos/AKrasavcev/MLOps-group/dispatches -f event_type=retrain \
  -F 'client_payload[reason]=LowLiveAccuracy' -F 'client_payload[extra_sets]=s4_sdd_train'
```

| Job | Step | What happens | If it fails |
|---|---|---|---|
| `train` | Data | `dvc pull prepare prepare_drift` (runner's own DVC key) | stop |
| | Train | `train.extra_sets` set in `params.yaml` by `python -m captionguard.params_edit` (`s4_sdd_train` = S4 retrain, `none` = LP-MC only), then `dvc repro -f -s train` + `-s evaluate`: always a fresh MLflow run | stop |
| | Gate | `python -m captionguard.gate` | stop, nothing registered (red gate run) |
| | Register | new version as `@candidate`, tag `retrain_reason`. The run summary compares candidate and champion metrics for the approver. Artifact `retrain-result`: `params.yaml`, `dvc.lock`, `metrics/metrics.json`, `models/run.json` | stop |
| `promote` | Approval | waits for a required reviewer of the `production` environment (Review deployments → Approve, or Reject) | rejected = nothing changes, the version stays `@candidate` |
| | Promote | checks that `@candidate` is still the version this run trained, then `@candidate` → `@champion` (old champion → `@previous`) | stop |
| | Deploy + smoke | the **running image** is redeployed pinned to the new version (`deploy_api.sh`), then the smoke test | auto-rollback, as in CD |

- Training needs the full data, so it runs on the prod runner (tailnet + DVC key), never on GitHub-hosted runners.
  Its venv (`requirements-dev.txt`) is made once per requirements hash in `~ghrunner/.cache/captionguard/` by
  [.github/actions/train-env](.github/actions/train-env/action.yml).
- The `train` job does not block CD or rollback (its own concurrency group). `promote` is in group `prod`.
- After a promotion, commit the `retrain-result` files to `master` so git matches the champion. CD then finds that
  `models/run.json` already has a version (`--if-new`) and leaves the aliases alone.
- Same steps by hand on prod: `make retrain`, then `python -m captionguard.register promote` and `make deploy`.

### Load test ([loadtest/](loadtest/))

```bash
pip install -r loadtest/requirements.txt   # Locust, into the dev venv (pandas is already there)
make loadtest                              # ~9 min; needs the API deployed (make deploy)
```

On prod: Actions → **Load test** → Run workflow; the results are a run artifact (`loadtest-results`).

[loadtest/run.sh](loadtest/run.sh) runs [Locust](loadtest/locustfile.py) twice against `http://localhost:8000/predict`
(NodePort, so kube-proxy spreads the load over all pods), each time with a 20 s ramp and a 120 s hold. While it runs,
it records the HPA every 10 s:

| Run | Load | Checks |
|---|---|---|
| `nfr03` | 50 RPS | NFR-03: p95 < 150 ms, errors ≤ 1 % |
| `scale` | `RPS_SCALE` (default 150) | NFR-05: the HPA scales out to ≥ 3 pods |
| cooldown | none, 240 s | the HPA scales back down (evidence only) |

- Every simulated user sends 1 request/s, so users = RPS. Each request opens its own TCP connection, because with
  keep-alive the pods the HPA adds later would get no traffic.
- Captions come from `data/processed/test.parquet` (after `dvc pull`), otherwise from the committed LP-MC fixture.
- Output in `loadtest/results/<UTC>/`: `summary.md` (PASS/FAIL per NFR, both runs, HPA timeline), Locust
  `*_report.html` + `*_stats.csv`, `hpa.csv`, `hpa-events.txt` (`kubectl describe hpa`). Commit the run you
  use as evidence. The script exits 1 if an NFR fails.
- Knobs: `RPS_SCALE`, `RPS_NFR03`, `RAMP`, `HOLD`, `COOLDOWN`, `SAMPLE`, `HOST`.

## Data pipeline

```bash
python -m venv .venv && source .venv/bin/activate
make install   # requirements-dev.txt + the captionguard package (editable)
dvc pull       # data from the DVC remote (needs the tailnet + your key, see below)
make data      # dvc repro: rebuilds only what is out of date -> data/processed/, data/drift/
make test      # unit + data contract tests on the committed fixture
make serve-local   # the API on http://localhost:8008 with models/model, no cluster needed
```

- Sources, pinned revisions and licenses of every dataset: [data/MANIFEST.yaml](data/MANIFEST.yaml).
- Split: LP-MusicCaps-MC's own train/test split. It is by clip, so no `ytid` is in both (checked).
- Balance: per clip, the human caption plus **one** LLM caption (`writing` / `summary` / `paraphrase`),
  drawn with seed `params.yaml: seed` from those with ≥ 15 words. `caption_attribute_prediction` is never used.
- Processed schema (`data/processed/{train,test}.parquet`): `item_id` (ytid), `text`, `label` (0 = human,
  1 = ai), `source` (`lpmc_human`, `lpmc_writing`, …), `n_words`. The rules are in
  [src/captionguard/data/contracts.py](src/captionguard/data/contracts.py).
- Drift sets (`data/drift/`, same schema, one source per file): `s1_lpmc_test` (copy of test), `s2_msd`
  (5k LP-MusicCaps-MSD tracks, ai), `s3_cc_test` (ConceptCaps, ai), `s4_sdd_train` / `s4_sdd_test`
  (Song Describer human captions, split 80/20 by track). Only `s4_sdd_train` may ever be trained on (S4 retrain). LP-MusicCaps-MSD is gated: downloading it again
  needs `HF_TOKEN` from an account that accepted its terms; everyone else uses `dvc pull`.
- The 15-word minimum lives in [src/captionguard/text.py](src/captionguard/text.py); the API imports it
  so the 422 rule matches training.

### Training

```bash
# your MLflow login from the prod owner (three export lines, never in the repo)
export MLFLOW_TRACKING_URI=https://aigm-a.tail0d18c6.ts.net MLFLOW_TRACKING_USERNAME=... MLFLOW_TRACKING_PASSWORD=...
make train     # dvc repro evaluate: baseline + v1 -> models/, metrics/metrics.json, one MLflow run
```

- `params.yaml: model.type` picks the model: `tfidf` (v1, char 2–5 + word 1–2 TF-IDF + LogisticRegression),
  `weak` (v3, red-gate demo), `baseline` (word count only). The length baseline is always trained too
  (nested MLflow run) because the gate compares against it.
- Threshold: best F1 on a validation split (20 % of train, grouped by `ytid`) among thresholds with
  FPR(human) ≤ `threshold.max_val_fpr`. It is stored inside the model and logged as a param.
- Every model is an MLflow pyfunc: DataFrame with `text` → DataFrame with `p_ai`, `label` (`human`/`ai`).
  `models/model` is the same model as the one logged to the run (`models/run.json` has the ids).
- Run tags: `git_commit`, `dvc_data_md5`, `dvc_drift_md5`, `seed`, `model_type`; inputs logged with `log_input`.
- Without `MLFLOW_TRACKING_URI`, runs go to a local `mlflow.db` (git-ignored). Those are drafts.

### Quality gate and registry

```bash
make gate                                    # all gates in params.yaml `gate:`; exit 1 if any fails
python -m captionguard.gate --set f1_ai_min=0.999   # red run without a weak model
make register                                # models/run.json -> new version of `captionguard`, @candidate
python -m captionguard.register promote      # @candidate -> @champion, old champion -> @previous
python -m captionguard.register rollback     # @champion -> @previous (again = undo); `make rollback` also redeploys
python -m captionguard.register register --promote  # first deploy: straight to @champion
```

Gates: F1(ai) ≥ 0.90, FPR(human) ≤ 0.05, F1 − baseline F1 ≥ 0.10, `ytid` overlap = 0.

S4 retrain and reproducibility (NFR-07):

```bash
make retrain     # dvc exp run -S train.extra_sets=[s4_sdd_train] -> gate -> register @candidate
make reproduce   # re-train from DVC data, compare with the committed metrics.json (±0.01)
```

| | LP-MC F1 | LP-MC FPR | Song Describer held-out FPR | ConceptCaps recall | MSD recall |
|---|---|---|---|---|---|
| v1 | 0.991 | 0.017 | 0.695 | 1.000 | 0.996 |
| v1 + `s4_sdd_train` | 0.989 | 0.005 | 0.046 | 0.997 | 0.878 |

Each version is tagged with `git_commit`, `dvc_data_md5`, `model_type`, `threshold` and the test metrics.

## Connecting to the DVC remote

Data and model artifacts are tracked with DVC. The DVC remote is an SSH server
(`pain-dvc`), reachable only over our Tailscale network. Git holds the remote URL
(`ssh://pain-dvc/srv/dvc`). Each machine adds its own user and key locally.

### 1. Join the Tailscale network

1. Install Tailscale: <https://tailscale.com/download>.
   - **WSL2:** install it **inside WSL** (`curl -fsSL https://tailscale.com/install.sh | sh`),
     then run `sudo tailscale up`.
2. Get access to tailnet or `pain-dvc` node.
3. Check that you can reach it:
   ```bash
   tailscale status          # pain-dvc should be listed
   tailscale ping pain-dvc
   ```
   If you got access through node sharing and the name `pain-dvc` doesn't resolve, use
   the node's `100.x.y.z` IP from `tailscale status` instead.

### 2. Create an SSH key and send the public part

```bash
ssh-keygen -t ed25519            # accept the defaults
cat ~/.ssh/id_ed25519.pub        # send this one line to Admin
```

Never share the private key (`id_ed25519` without `.pub`).

Once Admin has added your key, test it:

```bash
ssh dvc@pain-dvc 'echo ok'
```

### 3. Configure DVC in your clone

```bash
git clone https://github.com/AKrasavcev/MLOps-group.git
cd MLOps-group
python -m venv .venv && source .venv/bin/activate
make install                     # includes dvc[ssh]

# Machine-specific settings go to .dvc/config.local (git-ignored)
dvc remote modify --local storage user dvc
dvc remote modify --local storage keyfile ~/.ssh/id_ed25519

dvc pull
```

### 4. Daily use

```bash
dvc add data/<file-or-folder>    # start tracking data
git add data/<file-or-folder>.dvc data/.gitignore
git commit -m "Track <file-or-folder>"
dvc push                         # upload data to the remote
git push

dvc status -c                    # "Cache and remote 'storage' are in sync." = everything uploaded
```

### Troubleshooting

| Symptom | Fix |
|---|---|
| `Could not resolve hostname pain-dvc` | MagicDNS is off or the node is shared under another name. Use the IP from `tailscale status`. |
| `ssh -v` hangs at `expecting SSH2_MSG_KEX_ECDH_REPLY` (WSL2) | MTU problem on WSL's `eth0`. `sudo ip link set dev eth0 mtu 1500`. To keep it, add `[boot]` / `command = ip link set dev eth0 mtu 1500` to `/etc/wsl.conf`, then run `wsl --shutdown`. |
| `Permission denied (publickey)` | Your key isn't on the server yet, or `keyfile` in `.dvc/config.local` points to the wrong file. |
| `Connection timed out` | Tailscale isn't connected on one side. Check `tailscale status`. |
| `Not inside a DVC repo` | Run DVC commands from the repo root. |
