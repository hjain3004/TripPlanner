#!/usr/bin/env bash
# Replaces a live database with a backup file (docs/AWS_OPERATIONS_RUNBOOK.md section 14).
#
#   restore.sh accounts  FILE SHA256
#   restore.sh llm-spend FILE SHA256
#
# The file is checked before anything stops. Nothing is deleted: the database it replaces is moved
# aside, and is put back if the stack does not come up on the restored one.
#
# Restore llm-spend only if that file was lost: an older copy forgets recent Claude spending, so
# the application's own limits would allow that amount again.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/aws/common.sh
. "$HERE/common.sh"

case "${1:-}" in
  accounts) NAME=accounts.sqlite ;;
  llm-spend) NAME=llm_spend.sqlite3 ;;
  *) die "usage: restore.sh accounts|llm-spend FILE SHA256" ;;
esac
FILE="${2:-}" WANT="${3:-}"
[ -f "$FILE" ] || die "no such file"
CURRENT="$STATE_DIR/current.env"
[ -f "$CURRENT" ] || die "deploy a release first, then restore into it"

exec 9>"$STATE_DIR/lock"
flock -n 9 || die "a deploy or backup is running"

[ "$(sha256sum "$FILE" | cut -d' ' -f1)" = "$WANT" ] || die "SHA-256 does not match the backup's"
python3 - "$FILE" "$NAME" <<'PY' || die "the file is not a usable backup; nothing was changed"
import sqlite3, sys
try:
    db = sqlite3.connect(f"file:{sys.argv[1]}?immutable=1", uri=True)
    ok = db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
except sqlite3.DatabaseError as exc:
    sys.exit(f"not a readable database: {exc}")
if not ok or not tables or ("users" in tables) != (sys.argv[2] == "accounts.sqlite"):
    sys.exit("damaged, empty, or the wrong kind of database")
PY

DATA="${TRIPWISE_HOST_DATA_DIR:-$TRIPWISE_HOME/data/app}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

move_aside() { # DIRECTORY - the database and any journal files that belong to it
  mkdir "$1"
  for f in "$DATA/$NAME" "$DATA/$NAME-journal" "$DATA/$NAME-wal" "$DATA/$NAME-shm"; do
    if [ -e "$f" ]; then mv "$f" "$1/"; fi
  done
}
start() {
  release_compose "$CURRENT" up -d --wait --wait-timeout 240 >/dev/null 2>&1 && "$HERE/smoke.sh"
}

step "backup checked; stopping the stack"
release_compose "$CURRENT" stop >/dev/null 2>&1
move_aside "$DATA/replaced-$STAMP"
install -o 10001 -g 10001 -m 600 "$FILE" "$DATA/$NAME"
if start; then
  step "RESTORED $NAME. Sign in with a known account, then delete $DATA/replaced-$STAMP"
  exit 0
fi
step "the stack did not pass its checks; putting the replaced database back"
release_compose "$CURRENT" stop >/dev/null 2>&1 || true
move_aside "$DATA/rejected-$STAMP"
find "$DATA/replaced-$STAMP" -mindepth 1 -maxdepth 1 -exec mv {} "$DATA/" \;
start || die "RESTORE FAILED and the stack is down"
die "restore failed; the original database is in use again"
