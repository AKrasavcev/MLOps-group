#!/usr/bin/env bash
# Backup / restore of the team MLflow (T2.3). Runs on the host, not in the cluster,
# so a backup survives `make down` / a lost kind node.
#
#   bash scripts/mlflow_backup.sh backup             # -> $BACKUP_DIR/<UTC timestamp>/
#   bash scripts/mlflow_backup.sh restore [<dir>]    # into the current cluster (after `make up`);
#                                                    # default: newest backup in $BACKUP_DIR
#   bash scripts/mlflow_backup.sh list
#
# What is saved:
#   mlflow.dump        pg_dump -Fc of DB mlflow (runs, metrics, registry + aliases)
#   captionguard.dump  pg_dump -Fc of DB captionguard (prediction store)
#   artifacts.tar.gz   /mlartifacts of the MLflow pod (model files)
#   SHA256SUMS
# Not saved: DB mlflow_auth and the Postgres roles. Logins come from Terraform's
# passwords, and the mlflow-users Job recreates the users on every `make up`.
#
# Env:
#   KUBE_CONTEXT    default kind-captionguard
#   BACKUP_DIR      default ~/captionguard-backups
#   BACKUP_KEEP     keep this many newest backups locally and remotely (default 7)
#   BACKUP_REMOTE   optional offsite copy via tar over ssh, e.g. pain-dvc:mlflow-backups (home of user dvc)
#                   (best effort: a failed copy only warns, the local backup stays)
#   FORCE=1         restore without the confirmation prompt; backup even when MLflow has no runs
set -Eeuo pipefail
shopt -s inherit_errexit   # errors inside $(...) stop the script too

CTX=${KUBE_CONTEXT:-kind-captionguard}
NS=captionguard
BACKUP_DIR=${BACKUP_DIR:-$HOME/captionguard-backups}
KEEP=${BACKUP_KEEP:-7}
DBS=(mlflow captionguard)

k() { kubectl --context "$CTX" -n "$NS" "$@"; }
log() { echo "[mlflow-backup] $*" >&2; }

prune_local() {
  # Timestamp names sort chronologically; drop all but the newest $KEEP.
  ls -1d "$BACKUP_DIR"/20*Z 2>/dev/null | head -n -"$KEEP" | while read -r old; do
    log "prune $old"; rm -rf -- "$old"
  done
}

push_remote() {
  # tar over ssh: needs only sh + tar on the remote (the DVC LXC has no rsync).
  local src=$1 host=${BACKUP_REMOTE%%:*} path=${BACKUP_REMOTE#*:} name
  name=$(basename "$src")
  local ssh_cmd=(ssh -o BatchMode=yes -o ConnectTimeout=10 "$host")
  log "offsite copy -> $BACKUP_REMOTE/$name"
  # Unpack under .partial, rename when complete; prune to the newest $KEEP.
  if ! tar cf - -C "$(dirname "$src")" "$name" | timeout 600 "${ssh_cmd[@]}" \
      "set -e; mkdir -p '$path/.partial'; cd '$path'; tar xf - -C .partial
       mv '.partial/$name' '$name'
       ls -1d 20*Z | head -n -$KEEP | xargs -r rm -rf --"; then
    log "WARNING: offsite copy failed; local backup is still at $src"
  fi
}

count_runs() {
  # 0 also when MLflow has not created its tables yet (fresh DB).
  # A cluster that cannot be reached is an error (set -e), not 0.
  local has_table
  has_table=$(k exec deploy/postgres -- sh -c 'psql -U "$POSTGRES_USER" -d mlflow -Atc \
    "select to_regclass('"'"'public.runs'"'"') is not null"')
  if [ "$has_table" != t ]; then echo 0; return; fi
  k exec deploy/postgres -- sh -c 'psql -U "$POSTGRES_USER" -d mlflow -Atc "select count(*) from runs"'
}

backup() {
  local ts dir runs
  # An empty MLflow (e.g. right after `make up`) is not backed up: it would become the
  # newest backup, `make restore` would pick it, and pruning would drop the good ones.
  runs=$(count_runs)
  if [ "$runs" = 0 ] && [ "${FORCE:-}" != 1 ]; then
    log "MLflow has no runs, skipping the backup (nothing to lose; FORCE=1 backs it up anyway)"
    return 0
  fi
  log "MLflow has $runs runs"
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  dir="$BACKUP_DIR/$ts"
  mkdir -p "$dir.partial"
  trap 'rm -rf -- "$dir.partial"' ERR

  for db in "${DBS[@]}"; do
    log "pg_dump $db"
    k exec deploy/postgres -- sh -c "pg_dump -U \"\$POSTGRES_USER\" -Fc $db" > "$dir.partial/$db.dump"
  done
  log "tar /mlartifacts"
  k exec deploy/mlflow -- tar czf - -C /mlartifacts . > "$dir.partial/artifacts.tar.gz"
  gzip -t "$dir.partial/artifacts.tar.gz"

  {
    echo "created_utc: $ts"
    echo "kube_context: $CTX"
    echo "mlflow_image: $(k get deploy/mlflow -o jsonpath='{.spec.template.spec.containers[0].image}')"
    echo "postgres_image: $(k get deploy/postgres -o jsonpath='{.spec.template.spec.containers[0].image}')"
    echo "git_commit: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  } > "$dir.partial/INFO"
  (cd "$dir.partial" && sha256sum ./*.dump artifacts.tar.gz INFO > SHA256SUMS)

  mv "$dir.partial" "$dir"   # only complete backups get a timestamp name
  trap - ERR
  log "done: $dir ($(du -sh "$dir" | cut -f1))"
  prune_local
  if [ -n "${BACKUP_REMOTE:-}" ]; then push_remote "$dir"; fi
}

restore() {
  local dir=${1:-}
  if [ -z "$dir" ]; then
    dir=$(ls -1d "$BACKUP_DIR"/20*Z 2>/dev/null | tail -n 1 || true)
    [ -n "$dir" ] || { log "no backups in $BACKUP_DIR"; exit 1; }
    log "no backup given, using the newest: $dir"
  fi
  [ -f "$dir/SHA256SUMS" ] || { log "no SHA256SUMS in $dir"; exit 1; }
  (cd "$dir" && sha256sum -c --quiet SHA256SUMS)
  log "checksums OK: $dir"
  cat "$dir/INFO" >&2

  if [ "${FORCE:-}" != 1 ]; then
    read -r -p "Overwrite MLflow + prediction store in context '$CTX' with this backup? Type yes: " ans
    [ "$ans" = yes ] || { log "aborted"; exit 1; }
  fi

  # 1. Artifacts first, while MLflow still runs (it owns the PVC mount). Extracting
  #    only adds/overwrites files under run-id paths, so a running server is fine.
  #    './?*' = every entry except './' itself: the mount point belongs to root, and tar
  #    (running as user mlflow) would fail to set its mode/mtime.
  log "restore /mlartifacts"
  k exec -i deploy/mlflow -- tar xzf - -C /mlartifacts --wildcards './?*' < "$dir/artifacts.tar.gz"

  # 2. Stop MLflow so nothing holds the mlflow DB, then restore both DBs.
  log "scale mlflow to 0"
  k scale deploy/mlflow --replicas=0
  k wait --for=delete pod -l app=mlflow --timeout=120s || true
  for db in "${DBS[@]}"; do
    log "pg_restore $db"
    k exec deploy/postgres -- sh -c "psql -U \"\$POSTGRES_USER\" -d postgres -qAt -c \
      \"select pg_terminate_backend(pid) from pg_stat_activity where datname='$db' and pid<>pg_backend_pid()\"" >/dev/null
    k exec -i deploy/postgres -- sh -c \
      "pg_restore -U \"\$POSTGRES_USER\" -d $db --clean --if-exists --exit-on-error" < "$dir/$db.dump"
  done

  log "scale mlflow to 1"
  k scale deploy/mlflow --replicas=1
  k rollout status deploy/mlflow --timeout=300s
  log "restored from $dir. Check: python -c \"import mlflow; print(mlflow.MlflowClient().get_model_version_by_alias('captionguard','champion'))\""
}

case "${1:-}" in
  backup)  backup ;;
  restore) shift; restore "$@" ;;
  list)    ls -1d "$BACKUP_DIR"/20*Z 2>/dev/null | while read -r d; do echo "$d  $(du -sh "$d" | cut -f1)"; done ;;
  *) sed -n '2,24p' "$0"; exit 2 ;;
esac
