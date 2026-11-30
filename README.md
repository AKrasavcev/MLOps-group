# CaptionGuard (MLOps group project)

## Local cluster (kind)

The cluster is defined in Terraform ([terraform/](terraform/)). Every machine (prod and dev)
creates it the same way.

Prerequisites: Docker, [kind](https://kind.sigs.k8s.io/), kubectl, Terraform ≥ 1.6.

```bash
make up      # create the kind cluster "captionguard" (idempotent, safe to re-run)
make down    # delete the cluster and everything in it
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
pip install "dvc[ssh]"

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
