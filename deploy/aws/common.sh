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
ORIGIN_TLS_DIR="$TRIPWISE_HOME/origin-tls"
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
  # PostgreSQL on RDS: the relay carries the backend's connection to the one database host.
  local db_host
  db_host="$(database_host "$app_env")"
  if [ -n "$db_host" ]; then
    export TRIPWISE_DATABASE_HOST="$db_host" TRIPWISE_RDS_CA_FILE="$STATE_DIR/rds-ca.pem"
    install -d -m 755 "$dir/deploy/egress/stream.d"
    cat >"$dir/deploy/egress/stream.d/database.conf" <<CONF
map "" \$tripwise_database { default "$db_host:5432"; }
server {
    listen 5432;
    proxy_connect_timeout 10s;
    proxy_timeout 1h;
    proxy_pass \$tripwise_database;
}
CONF
    chmod 644 "$dir/deploy/egress/stream.d/database.conf"
    [[ " ${extra[*]} " == *compose.claude.yaml* ]] || extra+=(-f "$dir/deploy/compose.claude.yaml")
    extra+=(-f "$dir/deploy/compose.database.yaml")
  fi
  # The public edge: HTTPS for CloudFront on the host's port 443, with the secret-header check.
  local edge_env="$STATE_DIR/edge.env" domain secret
  if [ -f "$edge_env" ] && [ -s "$ORIGIN_TLS_DIR/origin.crt" ]; then
    domain="$(sed -n 's/^DOMAIN=//p' "$edge_env")"
    secret="$(sed -n 's/^ORIGIN_SECRET=//p' "$edge_env")"
    [[ "$domain" =~ ^[a-z0-9.-]+$ && "$secret" =~ ^[0-9a-f]{64}$ ]] || die "the edge settings are malformed"
    export TRIPWISE_ORIGIN_TLS_DIR="$ORIGIN_TLS_DIR"
    install -d -m 755 "$dir/deploy/nginx/edge"
    # The secret is readable by nginx only; the release directory is root's.
    cat >"$dir/deploy/nginx/edge/http-edge.conf" <<CONF
# Written by deploy/aws/common.sh. On 8443, CloudFront's port, a request without the secret is refused.
map "\$server_port:\$http_x_tripwise_origin_verify" \$tripwise_edge_refused {
    "8443:$secret"  0;
    "~^8443:"       1;
    default         0;
}
CONF
    cat >"$dir/deploy/nginx/edge/server-edge.conf" <<CONF
# Written by deploy/aws/common.sh: HTTPS for CloudFront, with the origin certificate.
listen 8443 ssl;
http2 on;
ssl_certificate     /etc/nginx/origin-tls/origin.crt;
ssl_certificate_key /etc/nginx/origin-tls/origin.key;
ssl_protocols       TLSv1.2 TLSv1.3;
ssl_session_cache   shared:tls:5m;
if (\$tripwise_edge_refused) { return 403; }
# Only CloudFront reaches 8443, and it puts the visitor's address last in X-Forwarded-For. On the
# loopback port nothing sends the header, so the address stays the caller's own.
set_real_ip_from 0.0.0.0/0;
set_real_ip_from ::/0;
real_ip_header X-Forwarded-For;
# Clerk's Frontend API for this domain (Content-Security-Policy in default.conf).
set \$tripwise_clerk_origin "https://clerk.$domain";
CONF
    chmod 644 "$dir/deploy/nginx/edge/"*.conf
    extra+=(-f "$dir/deploy/compose.edge.yaml")
  fi
  # An extra overlay lets a rehearsal replace the CloudWatch log driver; unset on the host.
  if [ -n "${TRIPWISE_EXTRA_COMPOSE_FILE:-}" ]; then extra+=(-f "$TRIPWISE_EXTRA_COMPOSE_FILE"); fi
  docker compose -p "$PROJECT" --env-file "$state" \
    -f "$dir/deploy/compose.yaml" -f "$dir/deploy/compose.aws.yaml" "${extra[@]}" "$@"
}

# database_host APP_ENV - the host of TRIPWISE_DATABASE_URL, or nothing. Prints no other part of it.
database_host() {
  [ -f "$1" ] || return 0
  python3 - "$1" <<'PY'
import re, sys, urllib.parse
for line in open(sys.argv[1]):
    m = re.fullmatch(r"TRIPWISE_DATABASE_URL='(.*)'\n?", line)
    if m:
        host = urllib.parse.urlsplit(m.group(1)).hostname or ""
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            sys.exit("TRIPWISE_DATABASE_URL has no usable host")
        print(host)
PY
}

# database_env APP_ENV OUT - libpq's own variables for TRIPWISE_DATABASE_URL, in a 0600 file for
# docker run --env-file, so the password never reaches a command line.
database_env() {
  python3 - "$1" "$2" <<'PY'
import os, re, sys, urllib.parse
url = None
for line in open(sys.argv[1]):
    m = re.fullmatch(r"TRIPWISE_DATABASE_URL='(.*)'\n?", line)
    if m:
        url = urllib.parse.urlsplit(m.group(1))
if url is None:
    sys.exit("TRIPWISE_DATABASE_URL is not set")
query = dict(urllib.parse.parse_qsl(url.query))
values = {
    "PGHOST": url.hostname, "PGPORT": str(url.port or 5432),
    "PGUSER": urllib.parse.unquote(url.username or ""),
    "PGPASSWORD": urllib.parse.unquote(url.password or ""),
    "PGDATABASE": url.path.lstrip("/"),
    "PGSSLMODE": query.get("sslmode", "verify-full"),
    "PGSSLROOTCERT": "/run/tripwise/rds-ca.pem",
}
fd = os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.writelines(f"{k}={v}\n" for k, v in values.items())
PY
}

# Client tools matching the server's major version: pg_dump 17 writes settings 16 cannot restore.
PG_CLIENT_16=postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93
PG_CLIENT_17=postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325

# pg_client ENV_FILE COMMAND... - runs a PostgreSQL client tool against the database, on the host's
# network (the database's security group admits the app server), with the RDS certificate.
pg_client() {
  local env_file="$1" image major
  shift
  major="$(docker run --rm --network host --env-file "$env_file" \
    -v "$STATE_DIR/rds-ca.pem:/run/tripwise/rds-ca.pem:ro" "$PG_CLIENT_17" \
    psql -XAtq -c 'SHOW server_version_num' | cut -c1-2)"
  case "$major" in
    16) image="$PG_CLIENT_16" ;;
    17) image="$PG_CLIENT_17" ;;
    *) die "unexpected PostgreSQL server version" ;;
  esac
  docker run --rm -i --network host --env-file "$env_file" \
    -v "$STATE_DIR/rds-ca.pem:/run/tripwise/rds-ca.pem:ro" -v "$WORK_DIR:/work" -w /work \
    "$image" "$@"
}

# pg_local COMMAND... - a PostgreSQL tool that reads or writes files in $WORK_DIR only, with no
# network at all (pg_restore --list).
pg_local() {
  docker run --rm --network none -v "$WORK_DIR:/work" -w /work "$PG_CLIENT_17" "$@"
}

# fetch_rds_ca - the RDS certificate bundle for us-east-2, which the backend checks the database with.
fetch_rds_ca() {
  local tmp="$STATE_DIR/rds-ca.pem.tmp"
  curl -fsSL --retry 5 -o "$tmp" "https://truststore.pki.rds.amazonaws.com/$AWS_REGION/$AWS_REGION-bundle.pem"
  grep -q 'BEGIN CERTIFICATE' "$tmp" || { rm -f "$tmp"; return 1; }
  chmod 644 "$tmp"
  mv "$tmp" "$STATE_DIR/rds-ca.pem"
}

put_metric() { # NAME VALUE
  aws cloudwatch put-metric-data --namespace TripWise --metric-name "$1" --value "$2" --unit Count
}
