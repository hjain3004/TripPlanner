#!/usr/bin/env bash
# Verified online backup of the application databases, copied off the instance.
# Run by the 6-hourly timer and by deploy.sh. The instance role can only add objects under
# backups/: it cannot read, list or delete what is already there.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/aws/common.sh
. "$HERE/common.sh"
: "${TRIPWISE_BACKUP_BUCKET:?missing from /etc/tripwise/host.conf}"

if [ "${TRIPWISE_LOCK_HELD:-0}" != 1 ]; then
  exec 9>"$STATE_DIR/lock"
  flock -w 600 9 || die "a deploy or restore has held the lock for 10 minutes"
fi

WORK="$(mktemp -d "$STAGING_DIR/run.XXXXXX")"
trap 'rm -rf "${WORK:?}"' EXIT   # copies contain user data; never leave them on the root volume

COMPOSE_PROJECT="$PROJECT" "$HERE/../../scripts/d1-backup.sh" "$WORK"
for file in "$WORK"/*.sqlite; do
  sum="$(sha256sum "$file" | cut -d' ' -f1)"
  aws s3 cp --only-show-errors --sse AES256 --metadata "sha256=$sum" \
    "$file" "s3://$TRIPWISE_BACKUP_BUCKET/backups/$(basename "$file")"
  step "uploaded $(basename "$file")"
done
put_metric BackupSucceeded 1
