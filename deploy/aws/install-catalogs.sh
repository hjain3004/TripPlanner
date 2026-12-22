#!/usr/bin/env bash
# Puts the regional place catalogs on the data volume. They are not in the repository or the image,
# and without them the application reports every region as unsupported.
#
#   on a computer that has them:
#     tar -C backend/catalogs -czf catalogs.tgz $(cd backend/catalogs && ls active_*-core.json)
#     sha256sum catalogs.tgz
#     aws s3 cp catalogs.tgz s3://<bucket>-backups/catalogs/catalogs.tgz      (as the administrator)
#   on the host:
#     /srv/tripwise/current/deploy/aws/install-catalogs.sh SHA256
#
# The stack restarts with them, which loses any planning job in progress. Later deploys keep them.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/aws/common.sh
. "$HERE/common.sh"
: "${TRIPWISE_BACKUP_BUCKET:?missing from /etc/tripwise/host.conf}"
WANT="${1:-}"
[[ "$WANT" =~ ^[0-9a-f]{64}$ ]] || die "usage: install-catalogs.sh SHA256"
[ -f "$STATE_DIR/current.env" ] || die "deploy a release first"

exec 9>"$STATE_DIR/lock"
flock -n 9 || die "a deploy, backup or restore is running"

TARGET="$CATALOGS_DIR/$WANT"
if [ ! -d "$TARGET" ]; then
  mkdir -p "$CATALOGS_DIR"
  WORK="$(mktemp -d "$CATALOGS_DIR/.incoming.XXXXXX")"
  trap 'rm -rf "${WORK:?}"' EXIT
  aws s3 cp --only-show-errors "s3://$TRIPWISE_BACKUP_BUCKET/catalogs/catalogs.tgz" "$WORK/catalogs.tgz"
  [ "$(sha256sum "$WORK/catalogs.tgz" | cut -d' ' -f1)" = "$WANT" ] || die "SHA-256 does not match"
  mkdir "$WORK/files"
  # Named files only: nothing else in the archive can reach the volume.
  tar -xzf "$WORK/catalogs.tgz" -C "$WORK/files" --no-same-owner --wildcards 'active_*-core.json'
  chmod -R a+rX "$WORK/files"
  mv "$WORK/files" "$TARGET"
fi
ln -sfn "$WANT" "$CATALOGS_DIR/current"
step "catalogs in place: $(find "$TARGET" -name 'active_*-core.json' | wc -l) regions; restarting"
release_compose "$STATE_DIR/current.env" up -d --wait --wait-timeout 240 >/dev/null 2>&1 &&
  "$HERE/smoke.sh"
