#!/usr/bin/env bash
# Read-only check of the running stack through the proxy, exactly as a browser reaches it.
# Creates no account, so it can run against real data at any time.
set -euo pipefail
BASE="${1:-http://127.0.0.1:${TRIPWISE_HTTP_PORT:-8080}}"

expect() { # STATUS PATH [CURL ARGS...]
  local want="$1" path="$2" got
  shift 2
  got="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$@" "$BASE$path" || true)"
  [ "$got" = "$want" ] || { echo "smoke: $path returned ${got:-nothing}, expected $want" >&2; exit 1; }
}

expect_any() { # "STATUS1 STATUS2 ..." PATH [CURL ARGS...]
  local wants="$1" path="$2" got
  shift 2
  got="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "$@" "$BASE$path" || true)"
  case " $wants " in *" ${got:-nothing} "*) ;; *) echo "smoke: $path returned ${got:-nothing}, expected one of $wants" >&2; exit 1 ;; esac
}
expect 200 /healthz
expect 200 /api/health/ready
# '/' serves the film home page (200) when the cabin films are on disk, and otherwise
# redirects to /how-it-works (307). Accept both so a filmless host still passes.
expect_any "200 307" /
expect 200 /plan
expect 401 /api/account/wallet # signed-out visitors must not reach account data
expect 404 /api/docs        # interactive API docs stay hidden
# A sign-in that must be refused, not crash. With this site's own form it reads the accounts
# database, which readiness does not; with Clerk the password form is closed (404) and a made-up
# token is refused, after the shared rate limiter has read the database.
config="$(curl -s -m 15 "$BASE/api/auth/config" || true)"
case "$config" in
  *'"provider":"clerk"'*)
    expect 404 /api/auth/login -H 'content-type: application/json' \
      -d '{"email":"nobody@smoke.invalid","password":"not-a-real-account"}'
    expect 401 /api/auth/clerk -X POST -H 'authorization: Bearer not-a-real-token'
    ;;
  *'"provider":"local"'*)
    expect 401 /api/auth/login -H 'content-type: application/json' \
      -d '{"email":"nobody@smoke.invalid","password":"not-a-real-account"}'
    ;;
  *) echo "smoke: /api/auth/config did not say how people sign in" >&2; exit 1 ;;
esac
echo "smoke: ok"
