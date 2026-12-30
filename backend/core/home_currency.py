"""Cards from another country, restated in the trip's currency before any maths runs.

The optimizer counts blocks of the trip's money, so a card that earns 1 point per USD 1 must first
become 1 point per INR 86.50. Every rounding here lowers what the card is said to earn.

A card's fee for foreign payments is only charged by the optimizer on spending abroad. A card from
another country would also charge it on payments in the traveler's own currency, which a plan cannot
show, so such a card is left out of the plan unless it has no such fee.
"""

from __future__ import annotations

from collections.abc import Collection

from core.db import KnowledgeBase
from core.models import Card, EarnRate, FxRate, PointValuation, Provenance, RewardRule

_ONE = 1_000_000


def _with_rate(fact: Provenance, rate: FxRate) -> Provenance:
    """A converted fact is only as sure as the exchange rate behind it."""
    return fact.model_copy(
        update={
            "needs_verification": fact.needs_verification or rate.provenance.needs_verification,
            "confidence": min(fact.confidence, rate.provenance.confidence),
        }
    )


def _earn(earn: EarnRate, rate: FxRate) -> EarnRate:
    amount = -(-earn.per_amount_minor * rate.rate_micro // _ONE)  # rounded up: fewer points
    return EarnRate(points=earn.points, per_amount_minor=amount, currency=rate.quote)


def _currencies(card: Card, rules: list[RewardRule], values: list[PointValuation]) -> set[str]:
    return {
        card.base_earn.currency,
        *(rule.earn.currency for rule in rules),
        *(value.currency for value in values),
    }


def in_home_currency(
    kb: KnowledgeBase, home_currency: str, card_ids: Collection[str]
) -> tuple[KnowledgeBase, list[str]]:
    """The same facts with these cards in ``home_currency``, and a note for each one left out."""
    cards: dict[str, Card] = {}
    rules: dict[str, list[RewardRule]] = {}
    values: dict[str, list[PointValuation]] = {}
    left_out: set[str] = set()
    notes: list[str] = []
    for card_id in sorted(set(card_ids)):
        if not kb.has_card(card_id):
            continue
        card = kb.card(card_id)
        held_rules, held_values = kb.rules_for_card(card_id), kb.valuations_for_card(card_id)
        found = _currencies(card, held_rules, held_values)
        name = f"{card.issuer} {card.name}"
        if found == {home_currency}:
            if card.forex_markup_bp is None:
                notes.append(
                    f"{name} is not used to pay abroad: its fee on those payments was not found."
                )
            continue
        if len(found) > 1:
            notes.append(f"{name} is not used: its facts are in more than one currency.")
            left_out.add(card_id)
            continue
        own = next(iter(found))
        if card.forex_markup_bp is None:
            notes.append(
                f"{name} is not used: it is a card in {own}, and its fee on payments in "
                f"{home_currency} was not found."
            )
            left_out.add(card_id)
            continue
        if card.forex_markup_bp > 0:
            notes.append(
                f"{name} is not used: it is a card in {own} that charges a fee on payments in "
                f"{home_currency}, which this plan cannot include."
            )
            left_out.add(card_id)
            continue
        rate = kb.fx_rate(own, home_currency)
        if rate is None or rate.rate_micro <= 0:
            notes.append(
                f"{name} is not used: there is no exchange rate from {own} to {home_currency}."
            )
            left_out.add(card_id)
            continue
        notes.append(
            f"{name} earns in {own}. Its points use an exchange rate from {rate.as_of.isoformat()}."
        )
        cards[card_id] = card.model_copy(
            update={
                "base_earn": _earn(card.base_earn, rate),
                "provenance": _with_rate(card.provenance, rate),
            }
        )
        rules[card_id] = [
            rule.model_copy(
                update={
                    "earn": _earn(rule.earn, rate),
                    "provenance": _with_rate(rule.provenance, rate),
                }
            )
            for rule in held_rules
        ]
        values[card_id] = [
            value.model_copy(
                update={
                    "value_micro_major_per_point": (
                        value.value_micro_major_per_point * rate.rate_micro // _ONE
                    ),
                    "currency": home_currency,
                    "provenance": _with_rate(value.provenance, rate),
                }
            )
            for value in held_values
        ]
    if not cards and not left_out:
        return kb, []
    return kb.with_cards(cards, rules, values, without=left_out), notes
