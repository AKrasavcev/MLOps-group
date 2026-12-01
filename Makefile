# Single entry point for common commands (AGENTS.md §6).
TF := terraform -chdir=terraform

.PHONY: up down tailnet

## up: create the local kind cluster from zero (idempotent, safe to re-run)
up:
	$(TF) init -input=false -upgrade=false
	$(TF) apply -input=false -auto-approve
	kubectl config use-context "$$($(TF) output -raw kube_context)"
	kubectl get nodes

## down: delete the cluster and everything in it
down:
	$(TF) destroy -input=false -auto-approve

## tailnet: (prod only) publish MLflow and Grafana on the tailnet over HTTPS (survives restarts)
tailnet:
	tailscale serve --bg --https=443 http://127.0.0.1:5000
	tailscale serve --bg --https=8443 http://127.0.0.1:3000
	tailscale serve status
