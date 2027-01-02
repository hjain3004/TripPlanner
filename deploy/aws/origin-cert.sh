#!/usr/bin/env bash
# The origin certificate: the one CloudFront checks when it connects to this server over HTTPS.
# A free Let's Encrypt certificate for <domain>, www.<domain> and origin.<domain>, proved through
# DNS: the instance role may write only those three _acme-challenge TXT records in the zone.
#
# Run by deploy.sh before the first public release, and daily by a timer; it renews 30 days
# before expiry and reloads nginx when the certificate changed. Running it means accepting Let's
# Encrypt's Subscriber Agreement for the owner's account (https://letsencrypt.org/repository/).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/aws/common.sh
. "$HERE/common.sh"

EDGE_ENV="$STATE_DIR/edge.env"
[ -f "$EDGE_ENV" ] || { step "no domain configured: nothing to do"; exit 0; }
DOMAIN="$(sed -n 's/^DOMAIN=//p' "$EDGE_ENV")"
ZONE="$(sed -n 's/^HOSTED_ZONE_ID=//p' "$EDGE_ENV")"
EMAIL="$(sed -n 's/^ACME_EMAIL=//p' "$EDGE_ENV")"
[[ "$DOMAIN" =~ ^[a-z0-9.-]+$ && "$ZONE" =~ ^Z[A-Z0-9]+$ ]] || die "the edge settings are malformed"

LEGO=goacme/lego:v4.31.0@sha256:9b1cac84ffee7c9117cad9b18bf2a3e527a4eea0e439f852f56f63b351c8cb7b
STORE="$ORIGIN_TLS_DIR/lego"
install -d -m 700 "$STORE"
install -d -m 755 "$ORIGIN_TLS_DIR"

action=(run)
if [ -s "$STORE/certificates/$DOMAIN.crt" ]; then action=(renew --days 30 --no-random-sleep); fi
before="$(sha256sum "$ORIGIN_TLS_DIR/origin.crt" 2>/dev/null | cut -d' ' -f1 || true)"

step "asking Let's Encrypt for the origin certificate (${action[0]})"
# The host network, so the client can reach the instance role's credentials (hop limit 1).
# This host's DNS resolver is the VPC resolver (10.20.0.2), whose view of the public zone lags
# behind a just-written record, so lego's propagation self-check against it times out even though
# Route 53 has published the _acme-challenge TXT. --dns.propagation-wait skips that self-check and
# instead waits a fixed 60s for Route 53 to publish; Let's Encrypt then validates against the real
# authoritative Route 53 servers. (In lego v4.31 --dns.propagation-wait is mutually exclusive with
# --dns.propagation-disable-ans, and on its own it disables the propagation check, so it is enough.)
docker run --rm --network host -v "$STORE:/data" \
  -e AWS_REGION=us-east-1 -e AWS_HOSTED_ZONE_ID="$ZONE" \
  "$LEGO" --accept-tos --email "$EMAIL" --dns route53 \
  --dns.propagation-wait 60s \
  --domains "$DOMAIN" --domains "www.$DOMAIN" --domains "origin.$DOMAIN" \
  --path /data "${action[@]}" >>"$LOG_DIR/origin-cert.log" 2>&1 ||
  die "Let's Encrypt did not issue or renew the certificate (log: $LOG_DIR/origin-cert.log)"

# nginx runs as user 101 and reads the key from a read-only mount.
install -m 644 "$STORE/certificates/$DOMAIN.crt" "$ORIGIN_TLS_DIR/origin.crt"
install -m 400 -o 101 -g 101 "$STORE/certificates/$DOMAIN.key" "$ORIGIN_TLS_DIR/origin.key"
after="$(sha256sum "$ORIGIN_TLS_DIR/origin.crt" | cut -d' ' -f1)"

if [ "$before" != "$after" ] && [ -f "$STATE_DIR/current.env" ]; then
  step "certificate changed; reloading nginx"
  release_compose "$STATE_DIR/current.env" exec -T proxy nginx -s reload >/dev/null 2>&1 ||
    step "nginx was not running; it reads the certificate when it starts"
fi
step "origin certificate is current"
