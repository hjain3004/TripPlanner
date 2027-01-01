"""The AWS files must not widen what the local stack locked down.

No Docker, Terraform or AWS account needed. Terraform's own guards are in
infra/terraform/tests/, and .github/workflows/infra-checks.yml runs them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parents[2]


class _ComposeLoader(yaml.SafeLoader):
    """Understands Compose's !reset and !override merge tags."""


def _plain(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return None


_ComposeLoader.add_constructor("!reset", _plain)
_ComposeLoader.add_constructor("!override", _plain)
OVERLAY = yaml.load(  # noqa: S506 - a SafeLoader subclass
    (ROOT / "deploy" / "compose.aws.yaml").read_text(), Loader=_ComposeLoader
)


def test_overlay_opens_no_port_and_gives_no_service_a_new_network_or_privilege() -> None:
    for name, service in OVERLAY["services"].items():
        assert set(service) <= {
            "build",
            "image",
            "pull_policy",
            "env_file",
            "volumes",
            "logging",
        }, name
    assert "networks" not in OVERLAY


def test_backend_refuses_to_start_on_an_unmounted_data_volume() -> None:
    (mount,) = OVERLAY["services"]["backend"]["volumes"]
    assert mount["target"] == "/data" and mount["bind"]["create_host_path"] is False


def test_the_server_accepts_no_inbound_connection() -> None:
    terraform = "\n".join(p.read_text() for p in (ROOT / "infra" / "terraform").glob("*.tf"))
    assert not re.search(r"^\s*(ingress|key_name)\b", terraform, re.M)
    # Two inbound rules: the database's, naming the app server's group, and the server's HTTPS
    # from CloudFront's prefix list, which exists only once the site has a domain.
    rules = dict(
        re.findall(
            r'resource "aws_vpc_security_group_ingress_rule" "(\w+)" \{(.*?)\n\}', terraform, re.S
        )
    )
    assert set(rules) == {"database_from_app", "origin_from_cloudfront"}
    database = rules["database_from_app"]
    assert "security_group_id            = aws_security_group.database.id" in database
    assert "referenced_security_group_id = aws_security_group.origin.id" in database
    edge = rules["origin_from_cloudfront"]
    assert "count             = local.edge" in edge
    assert "prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront[0].id" in edge
    assert "from_port         = 443" in edge and "to_port           = 443" in edge
    assert "cidr" not in database + edge


def test_host_scripts_never_trace_because_their_output_is_public() -> None:
    scripts = [
        *(ROOT / "deploy" / "aws").glob("*.sh"),
        *(ROOT / "infra" / "terraform" / "files").iterdir(),
    ]
    assert scripts
    for path in scripts:
        assert not re.search(r"set -\w*x|xtrace", path.read_text()), path.name


def test_backups_cover_accounts_and_the_claude_spend_ledger() -> None:
    for script in ("scripts/d1-backup.sh", "deploy/aws/backup-s3.sh"):
        text = (ROOT / script).read_text()
        assert "accounts.sqlite" in text and "llm_spend.sqlite3" in text, script


# Claude and the live sources the public site may use, and nothing else.
RELAY_HOSTS = [
    "api.anthropic.com",
    "mcp.kiwi.com",
    "mcp.trivago.com",
    "seats.aero",
    "overpass-api.de",
    "overpass.kumi.systems",
    "query.wikidata.org",
]


def test_only_the_relay_gets_out_and_only_to_the_listed_hosts() -> None:
    overlay = yaml.safe_load((ROOT / "deploy" / "compose.claude.yaml").read_text())
    assert set(overlay["services"]["backend"]) == {"depends_on"}  # stays on the internal network
    relay = overlay["services"]["egress"]
    assert relay["networks"]["internal"]["aliases"] == RELAY_HOSTS
    assert relay["read_only"] is True and relay["cap_drop"] == ["ALL"] and "ports" not in relay

    base = yaml.safe_load((ROOT / "deploy" / "compose.yaml").read_text())
    assert relay["image"] == base["services"]["proxy"]["image"]

    conf = (ROOT / "deploy" / "egress" / "nginx.conf").read_text()
    # Each name maps to itself: the relay never sends a name to another host.
    pairs = re.findall(r"^\s+([\w.-]+)\s+([\w.-]+):443;", conf, re.M)
    assert pairs == [(host, host) for host in RELAY_HOSTS]
    assert re.findall(r"proxy_pass\s+(\S+);", conf) == ["$destination"]


def test_every_live_host_the_code_calls_is_relayed() -> None:
    from api.runtime_config import PUBLIC_SITE_LIVE_PROVIDERS
    from gateway.live_places import _FAME_URL, _MAP_HOSTS
    from gateway.travel.adapters.kiwi.tool_policy import ALLOWED_HOSTS as KIWI
    from gateway.travel.adapters.seats_aero.tool_policy import ALLOWED_HOSTS as SEATS
    from gateway.travel.adapters.trivago.tool_policy import ALLOWED_HOSTS as TRIVAGO

    assert PUBLIC_SITE_LIVE_PROVIDERS == {"kiwi", "trivago", "seats_aero"}
    called = KIWI | TRIVAGO | SEATS | {urlparse(u).hostname for u in (*_MAP_HOSTS, _FAME_URL)}
    assert called <= set(RELAY_HOSTS)


def test_the_relay_is_included_for_claude_or_live_prices() -> None:
    text = (ROOT / "deploy" / "aws" / "common.sh").read_text()
    assert "TRIPWISE_LLM_PROVIDER='anthropic'" in text
    assert "TRIPWISE_GATEWAY_LIVE_ENABLED='(1|true|yes|on)'" in text


def test_the_database_route_keeps_the_backend_on_the_internal_network() -> None:
    overlay = yaml.safe_load((ROOT / "deploy" / "compose.database.yaml").read_text())
    backend = overlay["services"]["backend"]
    assert "networks" not in backend and "ports" not in backend
    (mount,) = backend["volumes"]
    assert mount["target"] == "/run/tripwise/rds-ca.pem" and mount["read_only"] is True
    relay = overlay["services"]["egress"]
    assert relay["networks"]["internal"]["aliases"] == [
        "${TRIPWISE_DATABASE_HOST:?set by deploy/aws/common.sh}"
    ]
    common = (ROOT / "deploy" / "aws" / "common.sh").read_text()
    # One fixed destination on 5432, written from the URL's host and nothing else.
    assert 'default "$db_host:5432"' in common and "listen 5432;" in common


def test_postgres_backups_are_checked_before_they_count() -> None:
    backup = (ROOT / "deploy" / "aws" / "backup-s3.sh").read_text()
    assert "pg_dump --format=custom" in backup
    assert "pg_restore --list" in backup and "TABLE public users" in backup
    assert backup.index("TABLE public users") < backup.index("put_metric BackupSucceeded")
    restore = (ROOT / "deploy" / "aws" / "restore.sh").read_text()
    assert "restore.sh postgres" in restore and "RENAME TO" in restore
    assert "DROP DATABASE $LIVE" not in restore  # the live database is renamed aside, never dropped


def test_the_database_password_never_reaches_a_command_line() -> None:
    common = (ROOT / "deploy" / "aws" / "common.sh").read_text()
    assert "--env-file" in common and "PGPASSWORD" in common
    for script in (ROOT / "deploy" / "aws").glob("*.sh"):
        assert "TRIPWISE_DATABASE_URL=" not in script.read_text().replace(
            "TRIPWISE_DATABASE_URL='", ""
        ), script.name


def test_the_public_edge_opens_only_https_and_checks_the_secret() -> None:
    overlay = yaml.safe_load((ROOT / "deploy" / "compose.edge.yaml").read_text())
    assert set(overlay["services"]) == {"proxy"}
    assert overlay["services"]["proxy"]["ports"] == ["443:8443"]
    nginx = (ROOT / "deploy" / "nginx" / "default.conf").read_text()
    assert "include /etc/nginx/edge/http-*.conf;" in nginx
    assert "include /etc/nginx/edge/server-*.conf;" in nginx
    common = (ROOT / "deploy" / "aws" / "common.sh").read_text()
    assert '"~^8443:"       1;' in common
    assert "if (\\$tripwise_edge_refused) { return 403; }" in common
    assert "ssl_protocols       TLSv1.2 TLSv1.3;" in common
    render = (ROOT / "deploy" / "aws" / "render-env.sh").read_text()
    # The origin secret goes to the edge file, never into the backend's environment.
    assert "/edge/" in render and "edge.env" in render


def test_clerk_can_load_only_from_the_sites_own_frontend_api() -> None:
    nginx = (ROOT / "deploy" / "nginx" / "default.conf").read_text()
    # Empty unless the public edge names the domain: then only clerk.<domain> is added.
    assert 'set $tripwise_clerk_origin "";' in nginx
    default = nginx.index('set $tripwise_clerk_origin "";')
    assert default < nginx.index("include /etc/nginx/edge/server-*.conf;")
    csp = next(line for line in nginx.splitlines() if "script-src" in line)
    clerk_scripts = "$tripwise_clerk_origin https://challenges.cloudflare.com;"
    assert f"script-src 'self' 'unsafe-inline' {clerk_scripts}" in csp
    assert "connect-src 'self' https://tiles.openfreemap.org $tripwise_clerk_origin;" in csp
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    common = (ROOT / "deploy" / "aws" / "common.sh").read_text()
    assert 'set \\$tripwise_clerk_origin "https://clerk.$domain";' in common
    terraform = (ROOT / "infra" / "terraform" / "edge.tf").read_text()
    assert 'resource "aws_route53_record" "clerk"' in terraform


def test_the_origin_certificate_covers_the_site_and_the_origin() -> None:
    script = (ROOT / "deploy" / "aws" / "origin-cert.sh").read_text()
    for name in ('"$DOMAIN"', '"www.$DOMAIN"', '"origin.$DOMAIN"'):
        assert f"--domains {name}" in script
    assert "@sha256:" in script and "--network host" in script
    terraform = (ROOT / "infra" / "terraform" / "edge.tf").read_text()
    assert '"_acme-challenge.${n}"' in terraform and 'values   = ["TXT"]' in terraform


def test_the_deploy_smoke_check_knows_both_ways_of_signing_in() -> None:
    smoke = (ROOT / "deploy" / "aws" / "smoke.sh").read_text()
    # Under Clerk the password form answers 404: a smoke expecting 401 would roll back every deploy.
    assert "/api/auth/config" in smoke
    assert "expect 401 /api/auth/clerk -X POST" in smoke
    assert smoke.count("expect 401 /api/auth/login") == 1 and "expect 404 /api/auth/login" in smoke
