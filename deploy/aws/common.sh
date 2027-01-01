# shellcheck shell=bash
# Shared by the host scripts in this directory; sourced, never executed.
#
# SSM command output reaches GitHub Actions logs, and this repository is public. These scripts
# therefore print step names only: details go to a root-only log on the host, shell tracing is
# never used, and no environment file or parameter value is ever printed.
umask 077

# Host settings written once by Terraform's bootstrap script (names, not secrets).
HOST_CONF="${TRIPWISE_HOST_CONF:-/etc/tripwise/host.conf}"
# shellcheck disable=SC1090
if [ -f "$HOST_CONF" ]; then . "$HOST_CONF"; fi

TRIPWISE_HOME="${TRIPWISE_HOME:-/srv/tripwise}"
STATE_DIR="$TRIPWISE_HOME/deploy"
RELEASES_DIR="$TRIPWISE_HOME/releases"
STAGING_DIR="$TRIPWISE_HOME/backup-staging"
LOG_DIR="${TRIPWISE_LOG_DIR:-/var/log/tripwise}"
CATALOGS_DIR="${TRIPWISE_HOST_CATALOGS_DIR:-$TRIPWISE_HOME/data/catalogs}"
PROJECT="${COMPOSE_PROJECT:-tripwise-d1}"
export AWS_REGION="${AWS_REGION:-us-east-2}"
export AWS_DEFAULT_REGION="$AWS_REGION"

mkdir -p "$STATE_DIR" "$RELEASES_DIR" "$STAGING_DIR" "$LOG_DIR"

step() { printf '%s %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }
die() { step "FAILED: $*" >&2; exit 1; }

# release_compose STATE_FILE ARGS... - docker compose for the release a state file describes.
release_compose() {
  local state="$1" commit dir extra=()
  shift
  commit="$(sed -n 's/^TRIPWISE_COMMIT=//p' "$state")"
  dir="$RELEASES_DIR/$commit"
  if [ -d "$CATALOGS_DIR/current" ]; then
    TRIPWISE_CATALOGS_DIR="$(readlink -f "$CATALOGS_DIR/current")"
    export TRIPWISE_CATALOGS_DIR
    extra+=(-f "$dir/deploy/compose.catalogs.yaml")
  fi
  # Read on every call, so a rollback that puts the old configuration back also puts back its route.
  local app_env="${TRIPWISE_APP_ENV_FILE:-$STATE_DIR/app.env}"
  if grep -qix "TRIPWISE_LLM_PROVIDER='anthropic'" "$app_env" 2>/dev/null \
    || grep -qiE "^TRIPWISE_GATEWAY_LIVE_ENABLED='(1|true|yes|on)'$" "$app_env" 2>/dev/null; then
    extra+=(-f "$dir/deploy/compose.claude.yaml")
  fi
  # An extra overlay lets a rehearsal replace the CloudWatch log driver; unset on the host.
  if [ -n "${TRIPWISE_EXTRA_COMPOSE_FILE:-}" ]; then extra+=(-f "$TRIPWISE_EXTRA_COMPOSE_FILE"); fi
  docker compose -p "$PROJECT" --env-file "$state" \
    -f "$dir/deploy/compose.yaml" -f "$dir/deploy/compose.aws.yaml" "${extra[@]}" "$@"
}

put_metric() { # NAME VALUE
  aws cloudwatch put-metric-data --namespace TripWise --metric-name "$1" --value "$2" --unit Count
}
