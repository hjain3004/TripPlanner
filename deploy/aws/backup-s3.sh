#!/usr/bin/env bash
# Verified backup of the application's data, copied off the instance.
# Run by the 6-hourly timer and by deploy.sh. Works whether or not the stack is running, so a fix can
# be deployed while the site is down. The instance role can only add objects under
# backups/: it cannot read, list or delete what is already there.
#
# With TRIPWISE_DATABASE_URL set (PostgreSQL on RDS) it takes a pg_dump of the whole database:
# accounts, trips, sessions, planning jobs and every spend and live-search ledger. Otherwise it
# copies the SQLite files as before.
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
WORK_DIR="$WORK"
trap 'rm -rf "${WORK:?}"' EXIT   # copies contain user data; never leave them on the root volume
APP_ENV="${TRIPWISE_APP_ENV_FILE:-$STATE_DIR/app.env}"

if [ -n "$(database_host "$APP_ENV")" ]; then
  STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
  database_env "$APP_ENV" "$WORK/pg.env"
  [ -f "$STATE_DIR/rds-ca.pem" ] || fetch_rds_ca || die "could not fetch the RDS certificate"
  # One consistent snapshot of every schema, compressed; ownership is left out so it restores
  # into any database this app's user owns.
  pg_client "$WORK/pg.env" pg_dump --format=custom --compress=6 --no-owner --no-privileges \
    --file "postgres-$STAMP.dump" || die "pg_dump failed"
  rm -f "$WORK/pg.env"
  # A dump that pg_restore cannot list, or that has no accounts table, is not a backup.
  pg_local pg_restore --list "postgres-$STAMP.dump" >"$WORK/list.txt" 2>/dev/null ||
    die "the dump cannot be read back"
  grep -q ' TABLE public users ' "$WORK/list.txt" || die "the dump has no accounts table"
  rm -f "$WORK/list.txt"
else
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
fi
for file in "$WORK"/*.sqlite "$WORK"/*.dump; do
  [ -e "$file" ] || continue
  sum="$(sha256sum "$file" | cut -d' ' -f1)"
  aws s3 cp --only-show-errors --sse AES256 --metadata "sha256=$sum" \
    "$file" "s3://$TRIPWISE_BACKUP_BUCKET/backups/$(basename "$file")"
  step "uploaded $(basename "$file")"
done
put_metric BackupSucceeded 1
