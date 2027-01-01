#!/usr/bin/env bash
# Deploys one commit of the stack by image digest, and puts the previous release back if the new
# one does not become healthy. Runs as root on the host, started by the SSM deploy document.
#
#   deploy.sh COMMIT_SHA BACKEND_DIGEST FRONTEND_DIGEST      (digests: sha256:<64 hex>)
#
# To go back to an older release on purpose, deploy that commit again; its images are still in ECR.
# In-flight planning jobs are lost on every deploy: they live in the backend's memory.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/aws/common.sh
. "$HERE/common.sh"

COMMIT="${1:-}" BACKEND_DIGEST="${2:-}" FRONTEND_DIGEST="${3:-}"
[[ "$COMMIT" =~ ^[0-9a-f]{40}$ ]] || die "commit must be a full SHA"
for d in "$BACKEND_DIGEST" "$FRONTEND_DIGEST"; do
  [[ "$d" =~ ^sha256:[0-9a-f]{64}$ ]] || die "image digests must look like sha256:<64 hex>"
done
: "${TRIPWISE_REGISTRY:?missing from /etc/tripwise/host.conf}"

exec 9>"$STATE_DIR/lock"
flock -n 9 || die "another deploy, backup or restore is running"

LOG="$LOG_DIR/deploy-$(date -u +%Y%m%dT%H%M%SZ).log"
CURRENT="$STATE_DIR/current.env" PREVIOUS="$STATE_DIR/previous.env" NEXT="$STATE_DIR/next.env"

cat > "$NEXT" <<STATE
TRIPWISE_COMMIT=$COMMIT
TRIPWISE_BACKEND_IMAGE=$TRIPWISE_REGISTRY/tripwise-backend@$BACKEND_DIGEST
TRIPWISE_FRONTEND_IMAGE=$TRIPWISE_REGISTRY/tripwise-frontend@$FRONTEND_DIGEST
STATE

start_release() { # STATE_FILE - start, wait for health, smoke
  release_compose "$1" up -d --wait --wait-timeout 240 --remove-orphans >>"$LOG" 2>&1 &&
    "$HERE/smoke.sh" >>"$LOG" 2>&1
}

if [ -f "$CURRENT" ]; then
  step "backing up before the deploy"
  TRIPWISE_LOCK_HELD=1 "$HERE/backup-s3.sh" >>"$LOG" 2>&1 ||
    die "pre-deploy backup failed; nothing was changed (log: $LOG)"
else
  step "first deploy on this host: nothing to back up"
fi

step "reading configuration"
if [ -f "$STATE_DIR/app.env" ]; then cp -p "$STATE_DIR/app.env" "$STATE_DIR/app.env.previous"; fi
"$HERE/render-env.sh" >>"$LOG" 2>&1 || die "could not read configuration (log: $LOG)"

restore_env() {
  if [ -f "$STATE_DIR/app.env.previous" ]; then
    cp -p "$STATE_DIR/app.env.previous" "$STATE_DIR/app.env"
  fi
}

if [ -n "$(database_host "$STATE_DIR/app.env")" ]; then
  step "fetching the database certificate"
  if ! fetch_rds_ca >>"$LOG" 2>&1 && [ ! -f "$STATE_DIR/rds-ca.pem" ]; then
    restore_env
    die "could not fetch the RDS certificate; the running release was not touched (log: $LOG)"
  fi
fi

# The public edge needs its origin certificate before the release that serves it starts. Until
# the domain's name servers point at Route 53 this cannot succeed; the site then stays private.
if [ -f "$STATE_DIR/edge.env" ] && [ ! -s "$ORIGIN_TLS_DIR/origin.crt" ]; then
  step "getting the origin certificate for the public edge"
  "$HERE/origin-cert.sh" >>"$LOG" 2>&1 ||
    step "no origin certificate yet (is the domain delegated to Route 53?); staying private"
fi

step "pulling images"
DOCKER_AUTH="$(mktemp -d)"
trap 'rm -rf "${DOCKER_AUTH:?}"' EXIT
if ! {
  aws ecr get-login-password |
    docker --config "$DOCKER_AUTH" login --username AWS --password-stdin "$TRIPWISE_REGISTRY" &&
    docker --config "$DOCKER_AUTH" pull "$TRIPWISE_REGISTRY/tripwise-backend@$BACKEND_DIGEST" &&
    docker --config "$DOCKER_AUTH" pull "$TRIPWISE_REGISTRY/tripwise-frontend@$FRONTEND_DIGEST"
} >>"$LOG" 2>&1; then
  restore_env
  die "could not pull the images; the running release was not touched (log: $LOG)"
fi

step "starting $COMMIT"
if start_release "$NEXT"; then
  if [ -f "$CURRENT" ]; then mv "$CURRENT" "$PREVIOUS"; fi
  mv "$NEXT" "$CURRENT"
  ln -sfn "$RELEASES_DIR/$COMMIT" "$TRIPWISE_HOME/current"
  rm -f "${STATE_DIR:?}/app.env.previous"
  # Keep the images and files of the running and previous releases; the root volume is small.
  for repo in backend frontend; do
    docker image ls --digests --format '{{.Repository}}@{{.Digest}}' "$TRIPWISE_REGISTRY/tripwise-$repo" |
      while read -r image; do
        grep -qsF "$image" "$CURRENT" "$PREVIOUS" || docker image rm "$image" >>"$LOG" 2>&1 || true
      done
  done
  for dir in "$RELEASES_DIR"/*/; do
    old="$(basename "$dir")"
    [[ "$old" =~ ^[0-9a-f]{40}$ ]] || continue
    grep -qsF "$old" "$CURRENT" "$PREVIOUS" || rm -rf "${RELEASES_DIR:?}/${old:?}"
  done
  step "DEPLOYED $COMMIT"
  exit 0
fi

release_compose "$NEXT" logs --no-color --tail 100 >>"$LOG" 2>&1 || true
if [ ! -f "$CURRENT" ]; then
  release_compose "$NEXT" down >>"$LOG" 2>&1 || true
  die "the first release did not become healthy; there is nothing to go back to (log: $LOG)"
fi
step "the new release did not become healthy; putting the previous one back"
restore_env
start_release "$CURRENT" || die "ROLLBACK ALSO FAILED: the site is down (log: $LOG)"
die "deploy failed; the previous release is running again (log: $LOG)"
