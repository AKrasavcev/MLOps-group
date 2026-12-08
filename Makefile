# Single entry point for common commands.
TF := terraform -chdir=terraform

.PHONY: up down destroy tailnet backup restore install data train gate register retrain reproduce image deploy smoke rollback loadtest lint test serve-local replay drift e2e

## up: create the local kind cluster from zero (idempotent, safe to re-run)
up:
	$(TF) init -input=false -upgrade=false
	$(TF) apply -input=false -auto-approve
	kubectl config use-context "$$($(TF) output -raw kube_context)"
	kubectl get nodes

## down: delete the cluster and all its data, but keep the generated passwords
##       (the next `make up` reuses them, so MLflow/Grafana logins stay the same).
##       Takes a `make backup` first; SKIP_BACKUP=1 skips it (e.g. cluster already broken)
down:
	@if [ "$(SKIP_BACKUP)" != 1 ]; then $(MAKE) backup || { echo "backup failed; not deleting the cluster (SKIP_BACKUP=1 to force)"; exit 1; }; fi
	$(TF) destroy -input=false -auto-approve -target=kind_cluster.this

## destroy: delete everything, including the passwords (next `make up` generates new ones)
destroy:
	$(TF) destroy -input=false -auto-approve

## tailnet: (prod only) publish MLflow and Grafana on the tailnet over HTTPS (survives restarts)
tailnet:
	tailscale serve --bg --https=443 http://127.0.0.1:5000
	tailscale serve --bg --https=8443 http://127.0.0.1:3000
	tailscale serve status

## backup: dump MLflow DB + prediction store + artifacts to ~/captionguard-backups/<UTC>/
##         (BACKUP_REMOTE=pain-dvc:mlflow-backups also copies offsite; keeps the newest BACKUP_KEEP=7)
backup:
	bash scripts/mlflow_backup.sh backup

## restore: restore the newest backup (or B=<backup dir>) into the running cluster (after `make up`);
##          asks first, FORCE=1 skips
restore:
	bash scripts/mlflow_backup.sh restore "$(B)"

## install: Python deps for data/training/tests + the captionguard package (editable), into the active venv
install:
	pip install -r requirements-dev.txt -e .

## data: download all datasets (pinned revisions), build data/processed/ and data/drift/
##       (from a clean clone run `dvc pull` first; the gated msd download needs HF_TOKEN)
data:
	dvc repro prepare prepare_drift

## train: train baseline + model, evaluate -> metrics/metrics.json; logs to $MLFLOW_TRACKING_URI
##        (team server: export your MLFLOW_TRACKING_* first; unset = local mlflow.db, drafts only)
train:
	dvc repro evaluate

## gate: fail (exit 1) if metrics/metrics.json misses any quality gate in params.yaml
gate:
	python -m captionguard.gate

## register: new MLflow version from models/run.json as @candidate (promote: python -m captionguard.register promote)
register:
	python -m captionguard.register register

## retrain: S4 retrain (LP-MC + s4_sdd_train) -> gate -> new version as @candidate. Promotion needs a human
##          (python -m captionguard.register promote). Leaves params.yaml with the new extra_sets.
retrain:
	dvc exp run -S 'train.extra_sets=[s4_sdd_train]'
	python -m captionguard.gate
	python -m captionguard.register register

## reproduce: NFR-07, re-train from the DVC data and compare with the committed metrics (±0.01)
reproduce:
	dvc repro -f -s train
	dvc repro -f -s evaluate
	python -m captionguard.reproduce

## image: build the API image captionguard/api:sha-<git sha> (docker/Dockerfile.api), no kind load, no deploy
image:
	BUILD_ONLY=1 bash scripts/deploy_api.sh

## deploy: build the API image, kind load, deploy k8s/api pinned to the current @champion version, wait for rollout
deploy:
	bash scripts/deploy_api.sh

## smoke: smoke test of the deployed API on localhost:8000 (V=<n>: /health must report model version n)
smoke:
	bash scripts/smoke_test.sh $(V)

## rollback: roll the API back, then smoke test. ARGS: --alias [--to-version N] (MLflow @champion -> @previous)
##           and/or --undo [--to-revision R] (kubectl rollout undo). On prod use the Rollback workflow instead.
rollback:
	bash scripts/rollback.sh $(ARGS)

## loadtest: Locust against the deployed API: 50 RPS (NFR-03 p95 < 150 ms), then RPS_SCALE (NFR-05 HPA >= 3 pods),
##           then a cooldown -> loadtest/results/<UTC>/summary.md (~9 min). Needs: pip install -r loadtest/requirements.txt
loadtest:
	bash loadtest/run.sh

## lint: ruff
lint:
	ruff check .

## test: unit + data contract tests (fixture only, no DVC remote or cluster needed)
test:
	pytest

## serve-local: run the API on :8008 with the DVC model (models/model), no cluster needed
serve-local:
	MODEL_URI=models/model uvicorn captionguard.api.app:app --port 8008

## replay: send a drift scenario to the API with true labels, S=s1|s2|s3|s4 (URL=... for another host)
replay:
	python -m captionguard.monitoring.replay $(S) $(if $(URL),--url $(URL))

## drift: run the drift check now instead of waiting for the CronJob
drift:
	kubectl --context kind-captionguard -n captionguard delete job drift-now --ignore-not-found
	kubectl --context kind-captionguard -n captionguard create job --from=cronjob/captionguard-drift drift-now
	kubectl --context kind-captionguard -n captionguard wait --for=condition=complete --timeout=180s job/drift-now
	kubectl --context kind-captionguard -n captionguard logs job/drift-now

## e2e: end-to-end tests on the running cluster, ~6 min: smoke, killed pod (NFR-04), S4 replay -> alerts (NFR-06)
e2e:
	E2E=1 pytest tests/e2e -v -s
