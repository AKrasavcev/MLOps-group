#!/bin/bash
# One-time setup of the self-hosted GitHub Actions runner on prod (label `prod`).
# Adapted from MLOps-BERT_Tiny scripts/setup_runner.sh: kind instead of minikube, and a
# dedicated user `ghrunner` without sudo (PLAN §2.9). Run from the repo root, as your own
# user (it needs gh) - the script calls sudo itself:
#   bash scripts/setup_runner.sh
# Re-running is safe: it re-registers the runner (--replace) and keeps the SSH key.
#
# ghrunner is in the `docker` group (needed for docker build / kind load / kind get kubeconfig).
# That is root-equivalent on this machine; it is still separate from your home and your keys.
set -euo pipefail
REPO="${REPO:-AKrasavcev/MLOps-group}"
RUNNER_VERSION="${RUNNER_VERSION:-2.338.2}"
RUNNER_USER=ghrunner
HOME_DIR="/home/$RUNNER_USER"
DIR="$HOME_DIR/actions-runner"
DVC_HOST=pain-dvc
RUNNER_KIND_LABEL=prod
as_runner() { sudo -u "$RUNNER_USER" -H "$@"; }

# Registration token (valid 1 h), fetched with your gh login.
TOKEN="$(gh api -X POST "repos/$REPO/actions/runners/registration-token" --jq .token)"

# 1. User: no sudo, docker group only.
if ! id "$RUNNER_USER" >/dev/null 2>&1; then
    sudo useradd --create-home --shell /bin/bash "$RUNNER_USER"
fi
sudo usermod -aG docker "$RUNNER_USER"

# 2. SSH key for the DVC remote + ssh config so dvc needs no config.local.
as_runner mkdir -p -m 700 "$HOME_DIR/.ssh"
if ! sudo test -f "$HOME_DIR/.ssh/pain_dvc"; then
    as_runner ssh-keygen -q -t ed25519 -N "" -C "ghrunner@$(hostname)" -f "$HOME_DIR/.ssh/pain_dvc"
fi
printf 'Host %s\n  User dvc\n  IdentityFile ~/.ssh/pain_dvc\n  IdentitiesOnly yes\n' "$DVC_HOST" \
    | as_runner tee "$HOME_DIR/.ssh/config" >/dev/null
# Trust the host key you already verified as yourself (no blind ssh-keyscan).
KNOWN="$(ssh-keygen -F "$DVC_HOST" -f "$HOME/.ssh/known_hosts" | grep -v '^#' || true)"
[ -n "$KNOWN" ] || { echo "Run 'ssh $DVC_HOST' once as yourself first (host key unknown)"; exit 1; }
echo "$KNOWN" | as_runner tee "$HOME_DIR/.ssh/known_hosts" >/dev/null

# 3. Runner binaries + registration.
as_runner mkdir -p "$DIR"
if ! sudo test -x "$DIR/config.sh"; then
    as_runner curl -fsSL -o "$DIR/runner.tgz" \
        "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
    as_runner tar xzf "$DIR/runner.tgz" -C "$DIR"
    as_runner rm "$DIR/runner.tgz"
fi
sudo -u "$RUNNER_USER" -H bash -c "cd '$DIR' && ./config.sh --unattended --replace \
    --url 'https://github.com/$REPO' --token '$TOKEN' \
    --name '$(hostname)-$RUNNER_KIND_LABEL' --labels $RUNNER_KIND_LABEL --work _work"
# Unlike minikube, kind needs no WSL_DISTRO_NAME workaround.

# 4. systemd service running as ghrunner.
# (home is 750, so cd as root, not as you)
sudo bash -c "cd '$DIR' && ./svc.sh install '$RUNNER_USER' && ./svc.sh start && ./svc.sh status | head -5"

echo
echo "Add this key to dvc@$DVC_HOST:~/.ssh/authorized_keys:"
sudo cat "$HOME_DIR/.ssh/pain_dvc.pub"
