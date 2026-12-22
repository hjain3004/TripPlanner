#!/usr/bin/env bash
# Publishes StackReady (1 or 0) every five minutes; the readiness alarm watches it.
set -euo pipefail
# shellcheck source=deploy/aws/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"
ready=0
if curl -fsS -o /dev/null -m 10 "http://127.0.0.1:${TRIPWISE_HTTP_PORT:-8080}/api/health/ready"; then
  ready=1
fi
put_metric StackReady "$ready"
