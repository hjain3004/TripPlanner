#!/usr/bin/env bash
# Read-only check of the running stack through the proxy, exactly as a browser reaches it.
# Creates no account: there is no account-deletion endpoint, so a throwaway user would stay.
set -euo pipefail
BASE="${1:-http://127.0.0.1:${TRIPWISE_HTTP_PORT:-8080}}"

expect() { # STATUS PATH [CURL ARGS...]
  local want="$1" path="$2" got
  shift 2
  got="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$@" "$BASE$path" || true)"
  [ "$got" = "$want" ] || { echo "smoke: $path returned ${got:-nothing}, expected $want" >&2; exit 1; }
}
expect 200 /healthz
expect 200 /api/health/ready
expect 200 /
expect 200 /plan
expect 401 /api/account/wallet # signed-out visitors must not reach account data
expect 404 /api/docs        # interactive API docs stay hidden
# A sign-in that must be refused, not crash: it reads the accounts database, which readiness does not.
expect 401 /api/auth/login -H 'content-type: application/json' \
  -d '{"email":"nobody@smoke.invalid","password":"not-a-real-account"}'
echo "smoke: ok"
