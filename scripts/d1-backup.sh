#!/usr/bin/env bash
# Consistent backup of the irreplaceable application data (accounts, wallets, planning
# sessions, audit events, and the Claude spend ledger when there is one) from a running stack, using SQLite's online-backup API - the
# only safe way to copy a database that is being written. Never `cp` a live .sqlite file.
#
#   scripts/d1-backup.sh [OUTPUT_DIR]          # default: ./backups
#   COMPOSE_PROJECT=tripwise-d1 scripts/d1-backup.sh
#
# tripwise.sqlite (the reference knowledge base) is NOT backed up: it is rebuilt from the
# seeds baked into the image on every start. See docs/DEPLOYMENT.md - 'Backups'.
set -euo pipefail
umask 077   # the backup contains user data; never create it world/group readable

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT="${COMPOSE_PROJECT:-tripwise-d1}"
OUT="${1:-$ROOT/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"

CID="$(docker compose -p "$PROJECT" -f "$ROOT/deploy/compose.yaml" ps -q backend)"
[ -n "$CID" ] || { echo "no running backend container for project $PROJECT" >&2; exit 1; }

# copy_db SOURCE_IN_CONTAINER OUTPUT_NAME TABLE_TO_COUNT
copy_db() {
  local source="$1" output="$OUT/$2-$STAMP.sqlite" table="$3" want have
  # Write inside the container's writable tmpfs, verify, then copy out.
  docker exec -i "$CID" python - "$source" "$table" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect("/tmp/backup.sqlite")
src.backup(dst)
dst.close()
check = sqlite3.connect("/tmp/backup.sqlite")
assert check.execute("PRAGMA integrity_check").fetchone() == ("ok",), "integrity_check failed"
rows = check.execute(f"SELECT COUNT(*) FROM {sys.argv[2]}").fetchone()[0]
print(f"backup verified: integrity ok, {rows} {sys.argv[2]}")
PY
  # `docker cp` cannot read a container tmpfs, so stream the verified file out instead.
  docker exec "$CID" cat /tmp/backup.sqlite > "$output"
  # A truncated stream must never leave a file that looks like a good backup: compare digests.
  want="$(docker exec "$CID" python -c "import hashlib; print(hashlib.sha256(open('/tmp/backup.sqlite','rb').read()).hexdigest())")"
  have="$(python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "$output")"
  if [ "$want" != "$have" ]; then
    rm -f "$output"
    echo "FAIL: copied backup does not match the verified in-container copy" >&2
    exit 1
  fi
  docker exec "$CID" rm -f /tmp/backup.sqlite
  echo "wrote $output sha256=$have (contains user data: protect it like a credential)"
}

copy_db /data/accounts.sqlite accounts users
# The Claude spend ledger enforces the lifetime and monthly limits. It exists once a paid model has
# been configured; losing it would reset those limits to zero spent.
if docker exec "$CID" test -f /data/llm_spend.sqlite3; then
  copy_db /data/llm_spend.sqlite3 llm-spend reservations
fi
