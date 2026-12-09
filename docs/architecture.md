# CaptionGuard — architecture

This describes what runs in the demo. Change it in the same PR as the component.
Requirements: [requirements.md](requirements.md). Operations: [runbook.md](runbook.md). How to run: [README](../README.md).

## 1. Overview

```mermaid
flowchart LR
  HF[(Hugging Face<br/>pinned revisions)] --> DVC

  subgraph Pipeline["DVC pipeline (dvc.yaml)"]
    DVC[download → prepare / prepare_drift<br/>→ reference → train → evaluate]
  end
  DVC <-->|dvc push / pull| REM[(DVC remote<br/>pain-dvc, SSH)]
  DVC -->|runs, metrics, model| MLF

  subgraph GH["GitHub Actions"]
    CI["CI (hosted): ruff, pytest, gitleaks,<br/>Trivy config, build, Trivy image, push"]
    CD["CD (prod runner): gate → register<br/>→ deploy → smoke → auto-rollback"]
    RT["Retrain (prod runner): train → gate<br/>→ @candidate → approval → promote"]
    RB[Rollback: alias / undo]
    TST["E2E, Load test (manual, prod runner)"]
  end
  CI -->|image sha-&lt;12&gt;| GHCR[(GHCR)]
  CI -->|green on master| CD
  GHCR --> CD

  subgraph K["kind cluster on prod"]
    subgraph NS["namespace captionguard"]
      API["captionguard-api<br/>FastAPI, HPA 2–5"]
      PG[(Postgres<br/>mlflow, mlflow_auth,<br/>captionguard)]
      MLF[MLflow + basic auth]
      DJ["CronJob captionguard-drift<br/>Evidently, every 2 min"]
    end
    subgraph MON["namespace monitoring"]
      PROM[Prometheus] --> AM[Alertmanager]
      PROM --> GRAF[Grafana]
    end
  end

  CD -->|kubectl apply -k| API
  RT --> MLF
  RB --> API
  MLF -->|models:/captionguard@champion| API
  API -->|predictions, feedback| PG
  DJ -->|last 500 texts| PG
  DJ -->|drift share| PG
  DJ -->|HTML report| MLF
  MLF --- PG
  PROM -->|ServiceMonitor /metrics| API
  USER([curator / client]) -->|/predict /feedback| API
  AM -.->|alert → person starts| RT
```

The retrain is started by a person (or `repository_dispatch`) after an alert, not automatically by Alertmanager.

## 2. Machines

| Machine | Role |
|---|---|
| **Prod** (`aigm-a`, WSL2) | kind cluster, team MLflow, monitoring, the only self-hosted runner (label `prod`), live demo. MLflow and Grafana published on the tailnet with `tailscale serve` (HTTPS) |
| **DVC store** (`pain-dvc`, Proxmox LXC) | DVC remote over SSH, reachable only on the tailnet; one key per member and one for the runner |
| **2 dev machines** | Their own kind cluster from the same Terraform; log runs to prod MLflow over the tailnet with personal logins |
| GitHub-hosted runners | CI only; no access to the tailnet or the cluster |

## 3. Components

| Component | Where | What it does |
|---|---|---|
| Cluster | `terraform/` (kind + Helm releases) | `make up` builds it from zero: kind with port mappings, platform chart, metrics-server, kube-prometheus-stack. Passwords from `random_password`, stored only in k8s Secrets |
| Platform chart | `k8s/platform/` | Postgres (DBs `mlflow`, `mlflow_auth`, `captionguard`), MLflow with basic auth (machine user `mlops-ci`, one login per member), ResourceQuota, NetworkPolicies, Secrets |
| Data pipeline | `dvc.yaml`, `src/captionguard/data/` | Download at pinned revisions; split by clip; one AI caption per clip; ≥ 15 words; drift sets S1–S4; data contract checks |
| Training | `src/captionguard/train.py`, `models/`, `evaluate.py` | Baseline + TF-IDF model as MLflow pyfunc; threshold on validation; sliced metrics → `metrics/metrics.json` |
| Gate and registry | `gate.py`, `register.py` | Four gates; register version; aliases `@candidate`, `@champion`, `@previous` |
| API | `src/captionguard/api/`, `docker/Dockerfile.api`, `k8s/api/` | FastAPI; loads `@champion` at startup and pins that version; stores predictions (in the background) and feedback in Postgres; Prometheus metrics. Non-root, read-only root FS, HPA on CPU (2–5 pods), RollingUpdate with `maxUnavailable: 0` |
| Monitoring | `k8s/api/servicemonitor.yaml`, `alerts.yaml`, `dashboard.json` | Scrape `/metrics`; 4 alerts (HighLatency, HighErrorRate, LowLiveAccuracy, DataDrift); Grafana dashboard *CaptionGuard* |
| Drift | `src/captionguard/monitoring/`, `k8s/api/drift-cronjob.yaml` | 6 style features of the last 500 texts vs `reference.csv` (LP-MC train); drift share to Postgres (shown on `/metrics`), report to MLflow. `make replay S=s1…s4` sends scenarios with true labels |
| Load test | `loadtest/` | Locust: 50 RPS for NFR-03, 150 RPS for HPA; results in `loadtest/results/` |
| Backup | `scripts/mlflow_backup.sh` | `make backup` / `make restore`: MLflow DB, prediction store, artifacts; copy to the DVC store |

## 4. Flows

**Train.** `make train` = `dvc repro evaluate` → MLflow run with params, metrics, slices, model, `git_commit`,
`dvc_data_md5` → `models/run.json` + `metrics/metrics.json` committed with `dvc.lock`.

**Deliver (push to `master`).**
1. CI on hosted runners: ruff, pytest (unit, data contract, small train on a committed fixture, gate on the committed
   metrics), manifest render, gitleaks, Trivy config, image build, Trivy image scan, push `ghcr.io/akrasavcev/captionguard-api:sha-<12>`.
2. CD on the prod runner: gate → register `models/run.json` as `@champion` if the run is new (old → `@previous`) →
   `deploy_api.sh` (`kubectl apply -k k8s/api` with the image tag and model version) → smoke test → on failure,
   alias back and `rollout undo`.

**Serve.** `POST /predict` → model → response with `request_id` and `model_version`; the text, label and `p_ai` go to
the `predictions` table, saved in batches by a background thread so `/predict` never waits for Postgres. Curators
send `POST /feedback`; live accuracy = last 200 labelled predictions of the served version.

**Monitor.** Prometheus scrapes the API every 15 s; the drift CronJob runs every 2 minutes. Alerts → runbook.

**Retrain (S4).** `retrain.yml` (by hand or `repository_dispatch`): `dvc pull` → `train.extra_sets: [s4_sdd_train]`
→ train + evaluate → gate → register `@candidate` → **waits for a required reviewer** of the `production`
environment → `@candidate` → `@champion` → redeploy the running image with the new version → smoke → auto-rollback
on failure.

**Rollback.** `rollback.yml` or `make rollback`: `--alias` (MLflow `@champion` → `@previous`, pods restart on it) or
`--undo` (`kubectl rollout undo`); both end with the smoke test.

## 5. Ports

| Service | Host (prod) | Tailnet |
|---|---|---|
| API | `localhost:8000` (NodePort 30800) | — |
| MLflow | `localhost:5000` (NodePort 30500) | `https://aigm-a.tail0d18c6.ts.net` |
| Grafana | `localhost:3000` (NodePort 30300) | `https://aigm-a.tail0d18c6.ts.net:8443` |
| Prometheus, Alertmanager | `kubectl port-forward` (9090, 9093) | — |

kind listens on `127.0.0.1` only; nothing is published beyond the tailnet.

## 6. Security

- Images: non-root (UID 10001), read-only root FS, no capabilities, no privilege escalation, `seccomp: RuntimeDefault`;
  tags are git SHAs, never `latest`.
- Secrets: generated by Terraform, stored only in k8s Secrets and GitHub Secrets; gitleaks in CI.
- Policies: default-deny ingress in `captionguard`; the API may only reach DNS, MLflow and Postgres; Postgres
  accepts only MLflow, the API and pods labelled `captionguard/db-access`. Enforced by kindnet.
- CI: Trivy fails on fixable HIGH/CRITICAL in the image and the config.
- Public repo with a self-hosted runner: self-hosted jobs run only on `master` pushes and manual dispatch, never on
  pull requests; the runner user has no sudo; the `production` environment needs one of the 3 members to approve.
