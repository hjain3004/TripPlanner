"""Synthetic, offline coverage for the observed hosted contract."""

from copy import deepcopy

import pytest

from gateway.travel.adapters.gondola.oauth import InMemoryTokenStore
from gateway.travel.adapters.openbnb.hosted_transport import (
    HostedOpenBnBTransport,
    map_hosted_search_payload,
)
from gateway.travel.errors import TravelGatewayError

BODY = {
    "searchUrl": "https://www.airbnb.com/s/Singapore/homes?checkin=2027-03-17&checkout=2027-03-21&adults=2&children=0&infants=0&currency=USD",
    "searchResults": [
        {
            "id": "12345678",
            "url": "https://www.airbnb.com/rooms/12345678",
            "structuredContent": {"primaryLine": "Entire rental unit in Singapore"},
            "structuredDisplayPrice": {
                "primaryLine": {"accessibilityLabel": "$500 USD total, originally $600 USD"},
                "explanationData": {
                    "priceDetails": "4 nights: $450 USD, Service fee: $50 USD, Total: $500 USD"
                },
            },
            "avgRatingA11yLabel": "4.95 out of 5 average rating, 12 reviews",
        }
    ],
}


def test_hosted_shape_is_mapped_without_inventing_an_amount():
    result = map_hosted_search_payload(BODY)
    item = result["searchResults"][0]
    assert item["structuredContent"]["primaryLine"]["body"] == "Entire rental unit in Singapore"
    assert item["structuredDisplayPrice"]["primaryLine"]["accessibilityLabel"] == "USD 500 total"
    assert (
        item["structuredDisplayPrice"]["explanationData"]["priceDetails"]["items"]
        == "4 nights: USD 450, Service fee: USD 50, Total: USD 500"
    )
    assert (
        BODY["searchResults"][0]["structuredContent"]["primaryLine"]
        == "Entire rental unit in Singapore"
    )


def test_ambiguous_original_label_is_not_silently_rewritten():
    body = deepcopy(BODY)
    body["searchResults"][0]["structuredDisplayPrice"]["primaryLine"]["accessibilityLabel"] = (
        "$500 USD total, another $600 USD"
    )
    result = map_hosted_search_payload(body)
    assert (
        "another"
        in result["searchResults"][0]["structuredDisplayPrice"]["primaryLine"]["accessibilityLabel"]
    )


def test_other_tools_are_rejected_before_token_lookup():
    transport = HostedOpenBnBTransport(InMemoryTokenStore())
    with pytest.raises(TravelGatewayError) as exc:
        import asyncio

        asyncio.run(transport.call_tool("maps_geocode", {}))
    assert exc.value.code == "permission_denied"


def test_hosted_tracking_parameters_are_removed_only_for_the_matching_listing():
    body = deepcopy(BODY)
    body["searchResults"][0]["url"] += "?tracking=opaque"
    result = map_hosted_search_payload(body)
    assert result["searchResults"][0]["url"] == "https://www.airbnb.com/rooms/12345678"
    body["searchResults"][0]["url"] = "https://evil.example/rooms/12345678?tracking=x"
    result = map_hosted_search_payload(body)
    assert result["searchResults"][0]["url"].startswith("https://evil.example/")


def test_explicit_discount_reconciles_without_inventing_taxes():
    from gateway.travel.adapters.openbnb.price import Money, reconcile_breakdown

    breakdown, reason = reconcile_breakdown(
        "4 nights: USD 600, Special offer: -USD 100, Total: USD 500",
        total=Money(50000, "USD"),
        nights=4,
    )
    assert reason is None
    assert breakdown is not None
    assert (breakdown.base_minor, breakdown.fees_minor, breakdown.taxes_minor) == (50000, 0, None)


def test_unlabelled_negative_line_is_not_admitted_as_a_discount():
    from gateway.travel.adapters.openbnb.price import Money, reconcile_breakdown

    breakdown, _ = reconcile_breakdown(
        "4 nights: USD 600, Mystery: -USD 100, Total: USD 500",
        total=Money(50000, "USD"),
        nights=4,
    )
    assert breakdown is None


def test_hosted_rounded_display_uses_exact_reconciled_itemized_total():
    body = deepcopy(BODY)
    item = body["searchResults"][0]["structuredDisplayPrice"]
    item["primaryLine"]["accessibilityLabel"] = "$500 USD total, originally $600 USD"
    item["explanationData"]["priceDetails"] = (
        "4 nights: $599.48 USD, Special offer: -$100 USD, Total: $499.48 USD"
    )
    result = map_hosted_search_payload(body)
    item = result["searchResults"][0]
    assert item["structuredDisplayPrice"]["primaryLine"]["accessibilityLabel"] == "USD 499.48 total"
    assert item["tripwise_exact_itemized_total"] is True


def test_hosted_rounded_display_cannot_override_unreconciled_total():
    body = deepcopy(BODY)
    item = body["searchResults"][0]["structuredDisplayPrice"]
    item["primaryLine"]["accessibilityLabel"] = "$500 USD total"
    item["explanationData"]["priceDetails"] = "4 nights: $400 USD, Total: $499.48 USD"
    item = map_hosted_search_payload(body)["searchResults"][0]
    assert item["structuredDisplayPrice"]["primaryLine"]["accessibilityLabel"] == "USD 500 total"
    assert "tripwise_exact_itemized_total" not in item


def test_hosted_provenance_does_not_deny_recorded_local_approval():
    from gateway.travel.adapters.openbnb.normalize import TERMS_VERSION

    assert "no human approval recorded" not in TERMS_VERSION
    assert "unreviewed" in TERMS_VERSION
    assert "personal" in TERMS_VERSION
