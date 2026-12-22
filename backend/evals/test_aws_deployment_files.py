"""The AWS files must not widen what the local stack locked down.

No Docker, Terraform or AWS account needed. Terraform's own guards are in
infra/terraform/tests/, and .github/workflows/infra-checks.yml runs them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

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
    assert "aws_vpc_security_group_ingress_rule" not in terraform
    assert not re.search(r"^\s*(ingress|key_name)\b", terraform, re.M)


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
