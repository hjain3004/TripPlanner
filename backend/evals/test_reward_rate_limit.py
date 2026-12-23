"""The review step's earn-rate limits, checked on whole reward rules.

A blocking finding stops a proposal from being approved, so the upper limit has
to admit the highest real rate and still stop that same rate when it is misread.
"""

from datetime import UTC, datetime

import pytest

from core.models import RewardRule
from ingestion.validation import _sanity_findings

NOW = datetime(2026, 12, 22, tzinfo=UTC)


def rate_findings(points: int, per_amount_minor: int) -> list[tuple[str, str]]:
    rule = RewardRule.model_validate(
        {
            "id": "portal-hotels",
            "card_id": "test-card",
            "description": "hotels through the bank's portal",
            "earn": {"points": points, "per_amount_minor": per_amount_minor, "currency": "INR"},
            "categories": ["hotels"],
            "channels": ["bank_portal"],
            "provenance": {
                "source_type": "manual_curation",
                "last_verified": "2026-12-22",
                "verified_by": "UNVERIFIED",
                "needs_verification": True,
                "confidence": 0.5,
            },
        }
    )
    return [
        (finding.code, finding.severity)
        for finding in _sanity_findings("reward_rules", rule.model_dump(), today=NOW)
        if finding.field_path == "earn"
    ]


@pytest.mark.parametrize(
    ("points", "per_amount_minor"),
    [
        pytest.param(50, 15_000, id="hdfc-smartbuy-hotels-50-per-150"),
        pytest.param(35, 10_000, id="upper-limit"),
        pytest.param(1, 100_000, id="lower-limit"),
    ],
)
def test_a_rate_within_the_limits_can_be_approved(points: int, per_amount_minor: int) -> None:
    assert rate_findings(points, per_amount_minor) == []


@pytest.mark.parametrize(
    ("points", "per_amount_minor"),
    [
        pytest.param(50, 10_000, id="50-per-150-misread-as-per-100"),
        pytest.param(3_501, 1_000_000, id="just-above-upper-limit"),
        pytest.param(1, 100_001, id="just-below-lower-limit"),
    ],
)
def test_a_rate_outside_the_limits_is_blocked(points: int, per_amount_minor: int) -> None:
    assert rate_findings(points, per_amount_minor) == [("implausible_rate", "blocking")]
