#!/usr/bin/env bash
# Verified online backup of the application databases, copied off the instance.
# Run by the 6-hourly timer and by deploy.sh. Works whether or not the stack is running, so a fix can
# be deployed while the site is down. The instance role can only add objects under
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

# SQLite's online-backup API, the only safe way to copy a database that may be being written.
python3 - "${TRIPWISE_HOST_DATA_DIR:-$TRIPWISE_HOME/data/app}" "$WORK" <<'PY'
import datetime, pathlib, sqlite3, sys
data, out = map(pathlib.Path, sys.argv[1:])
stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
# The spend ledger exists once a paid model has been configured. It enforces the lifetime limit.
for source, name, required in [
    ("accounts.sqlite", "accounts", True),
    ("llm_spend.sqlite3", "llm-spend", False),
]:
    if not (data / source).exists():
        if required:
            sys.exit(f"{source} is missing: is the data volume mounted?")
        continue
    # Not read-only: after a crash SQLite must first roll back the unfinished write.
    src = sqlite3.connect(f"file:{data / source}?mode=rw", uri=True, timeout=30)
    dst = sqlite3.connect(out / f"{name}-{stamp}.sqlite")
    src.backup(dst)
    if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        sys.exit(f"the copy of {source} failed its integrity check")
    dst.close()
    src.close()
PY
for file in "$WORK"/*.sqlite; do
  sum="$(sha256sum "$file" | cut -d' ' -f1)"
  aws s3 cp --only-show-errors --sse AES256 --metadata "sha256=$sum" \
    "$file" "s3://$TRIPWISE_BACKUP_BUCKET/backups/$(basename "$file")"
  step "uploaded $(basename "$file")"
done
put_metric BackupSucceeded 1
