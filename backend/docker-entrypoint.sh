#!/bin/sh
# Container entrypoint: validate -> seed -> serve. Uses the application's real startup path
# (api.runtime_config, core.db seed, and the accounts schema/migration path in the API
# lifespan); there is deliberately no second schema initialiser here.
set -eu

# 1. Required configuration. Failure prints variable NAMES only, never values.
python -m api.runtime_config

# 2. Rebuild the reference knowledge base from the seeds baked into this image, so the
#    data always matches the deployed code. It lives in its own database file: user
#    accounts, wallets and planning sessions (accounts.sqlite) are never touched.
python -m core.db seed

# 3. Serve. One process by default (SQLite files). With TRIPWISE_DATABASE_URL set, plans,
#    planning slots and ledgers live in PostgreSQL, and TRIPWISE_WEB_WORKERS processes can
#    share the load (step 1 refuses more than one without it).
#    --no-proxy-headers: api/limits.py decides which forwarded address to believe.
exec uvicorn api.main:app \
    --host 0.0.0.0 --port 8000 \
    --workers "${TRIPWISE_WEB_WORKERS:-1}" \
    --no-server-header --no-proxy-headers --timeout-graceful-shutdown 10
