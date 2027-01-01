from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from functools import lru_cache

from agents.explainer_brief import (
    CardStory,
    StoryRejected,
    build_explainer_brief,
    payment_reason,
    render_story,
)
from agents.llm import LLMClient, ModelNotUsed, complete_with_repair
from agents.models import (
    BudgetTotals,
    DraftItinerary,
    EstimatorResult,
    ExplainerOutput,
    FinalReport,
    KernelResult,
    PaymentStrategyRow,
    RegionCapability,
    RetrievalContext,
    SectionFreshness,
    SelectedHotelArea,
    TripSpec,
)
from agents.no_model import (
    NO_MODEL_CAVEAT,
    OVER_BUDGET_NOTE,
    explain_without_model,
    is_over_budget,
)
from agents.retrieval import area_display_name
from core.db import KnowledgeBase
from core.models import (
    Channel,
    LineAssignment,
    OptimizerResult,
    SpendCategory,
    TransferAdvice,
)
from core.optimizer.wording import card_name, group_indian, where, whole_amount

_BOOKABLE = frozenset(
    {SpendCategory.FLIGHTS, SpendCategory.HOTELS, SpendCategory.CAR_RENTAL}
)
RUPEE_RE = re.compile(r"₹\s?[0-9][0-9,]*")

_NUM = r"(?P<num>[0-9][0-9,]*(?:\.[0-9]+)?)"
_SCALE = (
    r"(?:\s?(?P<scale>(?i:k|m|mn|bn|thousand|million|billion|lakhs?|lacs?|crores?|cr))\b)?"
)
_SCALES = {
    "k": 1_000,
    "thousand": 1_000,
    "lakh": 100_000,
    "lac": 100_000,
    "m": 1_000_000,
    "mn": 1_000_000,
    "million": 1_000_000,
    "cr": 10_000_000,
    "crore": 10_000_000,
    "bn": 1_000_000_000,
    "billion": 1_000_000_000,
}
# How each currency a trip can be counted in is written, before and after a figure.
_WRITTEN = {
    "INR": (r"₹|\b(?i:Rs\.?|INR|rupees)", r"(?i:rupees?|INR|Rs)\b"),
    "AED": (r"\b(?i:AED|Dhs?\.?|dirhams?)", r"(?i:dirhams?|AED|Dhs?)\b"),
    "USD": (r"\$|\b(?i:USD)", r"(?i:dollars?|USD)\b"),
}
_OTHER = (
    r"[€£¥]|\b(?:SGD|EUR|GBP|JPY|THB|MYR|CHF|AUD|CAD|HKD)",
    r"(?:(?:SGD|EUR|GBP|JPY|THB|MYR|CHF|AUD|CAD|HKD)\b|(?i:(?:euros?|pounds?)\b))",
)


@lru_cache
def _figures(written: tuple[tuple[str, str], ...]) -> tuple[re.Pattern[str], re.Pattern[str]]:
    before = "|".join(first for first, _ in written)
    after = "|".join(second for _, second in written)
    return (
        re.compile(rf"(?:{before})\s?{_NUM}{_SCALE}"),
        re.compile(rf"{_NUM}{_SCALE}\s?(?:{after})"),
    )


_PERCENT_RE = re.compile(rf"{_NUM}\s?(?:%|(?i:per\s?cent|pct)\b)")
_POINTS_RE = re.compile(
    rf"{_NUM}{_SCALE}[\s-]?(?:(?:[A-Z][\w&-]*|bonus|reward|rewards|award|loyalty|card|credit"
    r"|airline|hotel|air|bank|extra|transfer)\s){0,3}(?i:points?|pts|miles)\b(?!\s+of\s+interest)"
)
_BARE_RE = re.compile(rf"(?<![\w.,]){_NUM}{_SCALE}")


def _prompt_amount(minor: int, currency: str) -> str:
    """The one spelling the model must copy; ``_display_amounts`` turns it into the page's."""
    return f"{'₹' if currency == 'INR' else f'{currency} '}{minor // 100:,}"


def _noun(currency: str) -> str:
    return "rupee" if currency == "INR" else currency


def _totals(result: OptimizerResult) -> BudgetTotals:
    return BudgetTotals(
        gross_minor=result.gross_minor,
        discounts_minor=result.discounts_minor,
        rewards_value_minor=result.rewards_value_minor,
        forex_fees_minor=result.forex_fees_minor,
        surcharges_minor=result.surcharges_minor,
        effective_cost_minor=result.effective_cost_minor,
        cash_outlay_now_minor=result.cash_outlay_now_minor,
        deferred_value_minor=result.deferred_value_minor,
        savings_pct_bp=result.savings_pct_bp,
    )


def _display_amounts(text: str) -> str:
    """Regroup the digits of amounts that already passed the groundedness check."""
    return RUPEE_RE.sub(
        lambda match: "₹" + group_indian(re.sub(r"[^0-9]", "", match.group(0)))
        + ("," if match.group(0).endswith(",") else ""),
        text,
    )


def _card_name(card_id: str, kb: KnowledgeBase | None) -> str:
    return card_name(kb.card(card_id)) if kb is not None and kb.has_card(card_id) else card_id


def _payment_sentence(assignment: LineAssignment, kb: KnowledgeBase | None) -> str:
    line = assignment.line
    has_card = assignment.card_id != "cash_only"
    card = _card_name(assignment.card_id, kb)
    amount = whole_amount(line.amount_minor, line.currency)
    if line.amount_minor == 0:
        return f"No price is listed for {line.label}, so there is nothing to compare cards on."
    if not has_card:
        return f"Pay {amount} for {line.label} {where(assignment.channel)}."
    titles = {offer.id: offer.title for offer in kb.offers()} if kb is not None else {}
    offers = [titles.get(offer.offer_id, offer.offer_id) for offer in assignment.offers_applied]
    offer_text = f", using the offer: {'; '.join(offers)}" if offers else ""
    return (
        f"Pay {amount} for {line.label} with "
        f"{card}, {where(assignment.channel)}{offer_text}."
    )


def _payment_rows(
    assignments: list[LineAssignment], kb: KnowledgeBase | None
) -> list[PaymentStrategyRow]:
    return [
        PaymentStrategyRow(
            line_id=assignment.line.id,
            label=assignment.line.label,
            card_id=assignment.card_id,
            channel=assignment.channel.value,
            offers=[offer.offer_id for offer in assignment.offers_applied],
            action_sentence=_payment_sentence(assignment, kb),
            why=payment_reason(assignment, kb),
        )
        for assignment in sorted(assignments, key=lambda row: row.line.id)
    ]


def _checklist(
    assignments: list[LineAssignment],
    transfer_advice: TransferAdvice | None,
    kb: KnowledgeBase | None,
) -> list[str]:
    # A recommended points plan comes first, because its own first step is the blocking
    # "see the award seats before you transfer" check (spec 07 §5).
    points_steps = [
        step
        for plan in (transfer_advice.plans if transfer_advice is not None else [])
        if transfer_advice is not None and plan.id == transfer_advice.recommendation.plan_id
        for step in plan.checklist_steps
    ]
    out = [
        *points_steps,
        "Check every price, and the card and offer terms, before you pay.",
    ]
    for assignment in sorted(assignments, key=lambda row: row.line.id):
        line = assignment.line
        ticket = line.id.startswith("poi:") and line.category is not SpendCategory.DINING
        if line.amount_minor == 0 or not (ticket or line.category in _BOOKABLE):
            continue  # Meals, daily spending and places without a price are not booked.
        action = f"{'Buy tickets for' if ticket else 'Book'} {line.label}"
        if assignment.channel is not Channel.POS_ABROAD:
            action += f" {where(assignment.channel)}"
        if assignment.card_id != "cash_only":
            action += f" with {_card_name(assignment.card_id, kb)}"
        if points_steps and line.category is SpendCategory.FLIGHTS:
            action = f"If you do not use the points plan above: {action[0].lower()}{action[1:]}"
        out.append(f"{action}.")
    return out


def _provenance_warnings(
    estimate: EstimatorResult, optimizer: OptimizerResult, transfer: TransferAdvice | None
) -> list[str]:
    warnings: set[str] = set()
    for assignment in optimizer.assignments:
        warnings.update(assignment.provenance_flags)
    if estimate.flight is not None and estimate.flight.provenance.needs_verification:
        warnings.add(f"flight:{estimate.flight.id}:needs_verification")
    if estimate.hotel is not None and estimate.hotel.provenance.needs_verification:
        warnings.add(f"hotel:{estimate.hotel.id}:needs_verification")
    if transfer is not None:
        for plan in transfer.plans:
            warnings.update(plan.provenance_flags)
    return sorted(warnings)


def _used_last_verified_dates(
    estimate: EstimatorResult, transfer: TransferAdvice | None
) -> list[date]:
    dates: list[date] = []
    if estimate.flight is not None:
        dates.append(estimate.flight.provenance.last_verified)
    if estimate.hotel is not None:
        dates.append(estimate.hotel.provenance.last_verified)
    if transfer is not None:
        dates.extend(plan.award.provenance.last_verified for plan in transfer.plans)
    return dates


def _footer(estimate: EstimatorResult, transfer: TransferAdvice | None) -> str:
    dates = _used_last_verified_dates(estimate, transfer)
    last_verified = min(dates).isoformat() if dates else "UNKNOWN"
    return (
        f"Computed from data last verified on {last_verified}; informational, not financial "
        "advice; verify prices and offer terms before paying."
    )


def _public_caveat(caveat: str) -> str:
    """The planner caveat carries the raw failure for the trace; travelers see what happened."""
    if caveat.startswith("Planner fallback used:"):
        return "Planner fallback used: the built-in scheduler arranged the days."
    return caveat


def _hotel_area(itinerary: DraftItinerary, estimate: EstimatorResult) -> SelectedHotelArea:
    if estimate.hotel is not None:
        return SelectedHotelArea(
            id=estimate.hotel.area,
            name=area_display_name(estimate.hotel.area),
            reason=f"The {estimate.hotel.style} sample hotel in this plan is here.",
        )
    return SelectedHotelArea(
        id=itinerary.hotel_area_id,
        name=area_display_name(itinerary.hotel_area_id),
        reason="Close to the places in this plan. No live hotel price was found for it.",
    )


def _template_explainer(kernel: KernelResult, currency: str) -> ExplainerOutput:
    totals = kernel.optimizer_result
    fees = "forex fees and booking fees" if totals.surcharges_minor else "forex fees"
    return ExplainerOutput(
        summary=(
            f"Estimated gross trip cost is {whole_amount(totals.gross_minor, currency)}; "
            "effective cost after "
            f"computed discounts, rewards value, and {fees} is "
            f"{whole_amount(totals.effective_cost_minor, currency)}."
        ),
        itinerary_overview="The itinerary uses only places listed on this site.",
        payment_overview="Each cost is matched with the card and offer worth the most to you.",
    )


def _allowed_currency_strings(estimate: EstimatorResult, kernel: KernelResult) -> set[str]:
    values: set[int] = {
        kernel.optimizer_result.gross_minor,
        kernel.optimizer_result.discounts_minor,
        kernel.optimizer_result.rewards_value_minor,
        kernel.optimizer_result.forex_fees_minor,
        kernel.optimizer_result.effective_cost_minor,
        kernel.optimizer_result.cash_outlay_now_minor,
        kernel.optimizer_result.deferred_value_minor,
    }
    if kernel.optimizer_result.surcharges_minor:
        values.add(kernel.optimizer_result.surcharges_minor)
    values.update(line.amount_minor for line in estimate.costed_trip.lines)
    values.update(assignment.benefit_minor for assignment in kernel.optimizer_result.assignments)
    if kernel.transfer_advice is not None:
        if kernel.transfer_advice.recommendation.max_taxes_minor is not None:
            values.add(kernel.transfer_advice.recommendation.max_taxes_minor)
        for plan in kernel.transfer_advice.plans:
            values.update(
                {
                    plan.total_fees_minor,
                    plan.effective_redemption_cost_minor,
                    plan.savings_vs_cash_minor,
                }
            )
    currency = estimate.costed_trip.home_currency
    return {_prompt_amount(value, currency) for value in values if value >= 0}


def _allowed_points(kernel: KernelResult) -> set[int]:
    allowed: set[int] = set()
    if kernel.transfer_advice is not None:
        for plan in kernel.transfer_advice.plans:
            allowed.update({plan.points_consumed, plan.existing_miles_used, plan.leftover_miles})
            allowed.update({plan.award.miles_cost, plan.award.miles_cost * plan.travelers})
            for step in plan.steps:
                allowed.update({step.amount_source, step.amount_dest})
        allowed.update(p.shortfall_points for p in kernel.transfer_advice.infeasible)
    return allowed


def _decimal_text(value: Decimal) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def find_ungrounded_figures(
    text: str, *, amounts: set[int], points: set[int], percents: set[str], currency: str
) -> list[str]:
    """Every amount, points total or percentage in ``text`` that was not computed.

    ``amounts`` are whole units of ``currency``, the trip's own. An amount in another currency is
    never computed for this summary, so it always counts as invented. A long bare number must
    match one of the totals.
    """
    invented: list[str] = []

    def _value(match: re.Match[str]) -> Decimal:
        number = Decimal(match["num"].replace(",", ""))
        scale = match.groupdict().get("scale")
        return number * _SCALES[scale.lower().removesuffix("s")] if scale else number

    def _take(pattern: re.Pattern[str], allowed: set[Decimal]) -> None:
        nonlocal text

        def _check(match: re.Match[str]) -> str:
            if _value(match) not in allowed:
                invented.append(match.group(0))
            return " "

        text = pattern.sub(_check, text)

    allowed_amounts = {Decimal(v) for v in amounts}
    allowed_points = {Decimal(v) for v in points}
    foreign = tuple(way for code, way in _WRITTEN.items() if code != currency)
    for pattern in _figures((*foreign, _OTHER)):
        _take(pattern, set())
    for pattern in _figures((_WRITTEN[currency],)):
        _take(pattern, allowed_amounts)
    _take(_PERCENT_RE, {Decimal(p) for p in percents})
    _take(_POINTS_RE, allowed_points)
    for match in _BARE_RE.finditer(text):
        value = _value(match)
        looks_like_a_year = re.fullmatch(r"(?:1[0-9]|20)[0-9]{2}", match.group(0)) is not None
        if value >= 1_000 and not looks_like_a_year:
            if value not in allowed_amounts | allowed_points:
                invented.append(match.group(0))
    return invented


def _is_grounded(output: ExplainerOutput, estimate: EstimatorResult, kernel: KernelResult) -> bool:
    text = "\n".join(
        [output.summary, output.itinerary_overview, output.payment_overview, *output.caveats]
    )
    allowed = _allowed_currency_strings(estimate, kernel)
    savings_bp = kernel.optimizer_result.savings_pct_bp
    return not find_ungrounded_figures(
        text,
        amounts={int(re.sub(r"[^0-9]", "", amount)) for amount in allowed},
        points=_allowed_points(kernel),
        percents={_decimal_text(Decimal(savings_bp) / 100)} if savings_bp >= 0 else set(),
        currency=estimate.costed_trip.home_currency,
    )


def _explainer_system(currency: str) -> str:
    example = _prompt_amount(19_403_200, currency)
    return (
        "You write concise TripPlanner report prose as ExplainerOutput JSON only. "
        f"Every {_noun(currency)} amount mentioned in your prose MUST be copied verbatim from the "
        f"allowed currency values provided in the prompt (e.g. {example}). "
        "Never compute, re-format, or invent currency amounts, points totals or percentages. "
        "Never mention cards, offers, providers, or facts absent from the supplied artifacts."
    )


def _explainer_user(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    kernel: KernelResult,
    critic_caveats: list[str],
) -> str:
    import json

    currency = estimate.costed_trip.home_currency
    allowed_amounts = sorted(_allowed_currency_strings(estimate, kernel))
    opt = kernel.optimizer_result

    trip_summary = {
        "origin": spec.origin_city,
        "destination": spec.destination_city,
        "nights": spec.nights,
        "travelers": spec.travelers,
        "style": spec.style,
        "interests": spec.interests,
        "hotel_area": itinerary.hotel_area_id,
        "days_count": len(itinerary.days),
    }

    budget_summary = {
        "gross_cost": _prompt_amount(opt.gross_minor, currency),
        "discounts": _prompt_amount(opt.discounts_minor, currency),
        "rewards_value": _prompt_amount(opt.rewards_value_minor, currency),
        "forex_fees": _prompt_amount(opt.forex_fees_minor, currency),
        "effective_cost": _prompt_amount(opt.effective_cost_minor, currency),
        "savings_bp": opt.savings_pct_bp,
    }
    if opt.surcharges_minor:
        budget_summary["booking_fees"] = _prompt_amount(opt.surcharges_minor, currency)

    return (
        f"Allowed currency values (any {_noun(currency)} figure in prose MUST match one of these "
        "verbatim):\n"
        f"{', '.join(allowed_amounts)}\n\n"
        f"Trip Summary:\n{json.dumps(trip_summary, indent=2)}\n\n"
        f"Budget Summary:\n{json.dumps(budget_summary, indent=2)}\n\n"
        f"Critic Caveats:\n{critic_caveats}"
    )


def _report_confidence(optimizer_confidence: float, estimate: EstimatorResult) -> float:
    """Cap report confidence by the flight and hotel price confidence.

    Sample flight and hotel seeds carry manual_curation with confidence 0.5, which
    would display as Medium (>= 0.5) on the page. Cap those below 0.5 so any plan
    built on sample prices shows Low confidence. A plan with no flight or no hotel price
    leaves out its largest costs, so it is no better than one with sample prices.
    """
    confidence = optimizer_confidence
    for pick in (estimate.flight, estimate.hotel):
        if pick is None:
            confidence = min(confidence, 0.4)
            continue
        confidence = min(confidence, pick.provenance.confidence)
        if pick.provenance.needs_verification and pick.provenance.source_type == "manual_curation":
            confidence = min(confidence, 0.4)
    return confidence


def build_final_report(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    kernel: KernelResult,
    retrieval: RetrievalContext,
    *,
    critic_caveats: list[str],
    explainer: ExplainerOutput,
    trace_id: str,
    region_capability: RegionCapability | None = None,
    freshness: SectionFreshness | None = None,
    kb: KnowledgeBase | None = None,
    reasons: Mapping[str, str] | None = None,
) -> FinalReport:
    optimizer = kernel.optimizer_result
    # ``over_budget`` puts an overrun beside the totals, so the note is not repeated here.
    caveats = [
        caveat
        for caveat in (*map(_public_caveat, critic_caveats), *explainer.caveats)
        if caveat != OVER_BUDGET_NOTE
    ]
    
    # Enrich itinerary items with rendering data
    poi_map = {p.id: p for p in retrieval.pois}
    ev_map = {ev.poi_id: ev for ev in retrieval.poi_provenance}
    
    for day in itinerary.days:
        for item in day.items:
            poi = poi_map.get(item.poi_id)
            if poi:
                item.name = poi.name
                item.category = next(iter(poi.tags), "other")
                item.lat = poi.lat
                item.lon = poi.lon
            ev = ev_map.get(item.poi_id)
            if ev:
                item.evidence = ev
    
    return FinalReport(
        trip_spec=spec,
        itinerary=itinerary,
        hotel_area=_hotel_area(itinerary, estimate),
        flights_pick=estimate.flight,
        hotel_pick=estimate.hotel,
        costed_trip=estimate.costed_trip,
        optimizer_result=optimizer,
        budget_totals=_totals(optimizer),
        payment_strategy=[
            row.model_copy(update={"why": reasons[row.line_id]})
            if reasons is not None and row.line_id in reasons
            else row
            for row in _payment_rows(optimizer.assignments, kb)
        ],
        transfer_advice=kernel.transfer_advice,
        booking_checklist=_checklist(optimizer.assignments, kernel.transfer_advice, kb),
        assumptions=[*estimate.assumptions, *optimizer.assumptions],
        provenance_warnings=_provenance_warnings(
            estimate, optimizer, kernel.transfer_advice
        ),
        confidence=_report_confidence(optimizer.confidence, estimate),
        over_budget=is_over_budget(spec, estimate.costed_trip),
        caveats=caveats,
        summary=explainer.summary,
        itinerary_overview=explainer.itinerary_overview,
        payment_overview=explainer.payment_overview,
        footer=_footer(estimate, kernel.transfer_advice),
        trace_id=trace_id,
        region_capability=region_capability,
        freshness=freshness or SectionFreshness(),
    )


def run_explainer(
    spec: TripSpec,
    itinerary: DraftItinerary,
    estimate: EstimatorResult,
    kernel: KernelResult,
    retrieval: RetrievalContext,
    *,
    critic_caveats: list[str],
    trace_id: str,
    llm: LLMClient,
    region_capability: RegionCapability | None = None,
    freshness: SectionFreshness | None = None,
    kb: KnowledgeBase | None = None,
    two_call: bool = False,
) -> FinalReport:
    if two_call:
        currency = estimate.costed_trip.home_currency
        explainer = explain_without_model(
            spec, itinerary, estimate, kernel, _template_explainer(kernel, currency)
        )
        caveats = list(critic_caveats)
        brief = build_explainer_brief(kernel, kb)
        reasons = None
        if brief is not None:
            try:
                story = llm.complete_json(
                    node="explainer",
                    system=brief.system,
                    user=brief.user_prompt,
                    schema=CardStory,
                    temperature=0.3,
                    max_tokens=4096,
                    timeout_s=30,
                )
                rendered = render_story(story, brief)
                explainer = explainer.model_copy(update={"payment_overview": rendered.overview})
                reasons = rendered.reasons
            except Exception as exc:
                code = exc.reason if isinstance(exc, StoryRejected) else "unavailable"
                logging.getLogger(__name__).warning(
                    "card explanation failed: %s (%s)", type(exc).__name__, code
                )
                caveats.append("The AI card notes were not available, so fixed rules wrote them.")
        return build_final_report(
            spec,
            itinerary,
            estimate,
            kernel,
            retrieval,
            critic_caveats=caveats,
            explainer=explainer,
            trace_id=trace_id,
            region_capability=region_capability,
            freshness=freshness,
            kb=kb,
            reasons=reasons,
        )
    caveats = list(critic_caveats)
    currency = estimate.costed_trip.home_currency
    try:
        explainer = complete_with_repair(
            llm,
            node="explainer",
            system=_explainer_system(currency),
            user=_explainer_user(
                spec, itinerary, estimate, kernel, critic_caveats
            ),
            schema=ExplainerOutput,
            temperature=0.3,
            max_tokens=2048,
            timeout_s=20,
        )
        if not _is_grounded(explainer, estimate, kernel):
            caveats.append(
                "Explainer groundedness gate failed;"
                " deterministic prose fallback used."
            )
            explainer = _template_explainer(kernel, currency)
        else:
            explainer = ExplainerOutput(
                summary=_display_amounts(explainer.summary),
                itinerary_overview=_display_amounts(explainer.itinerary_overview),
                payment_overview=_display_amounts(explainer.payment_overview),
                caveats=[_display_amounts(caveat) for caveat in explainer.caveats],
            )
    except ModelNotUsed:
        explainer = explain_without_model(
            spec, itinerary, estimate, kernel, _template_explainer(kernel, currency)
        )
        # First in the list, and once: a refresh starts from the plan's existing caveats.
        caveats = [NO_MODEL_CAVEAT, *(c for c in caveats if c != NO_MODEL_CAVEAT)]
    except Exception:
        caveats.append(
            "Explainer unavailable;"
            " deterministic prose fallback used."
        )
        explainer = _template_explainer(kernel, currency)
    return build_final_report(
        spec,
        itinerary,
        estimate,
        kernel,
        retrieval,
        critic_caveats=caveats,
        explainer=explainer,
        trace_id=trace_id,
        region_capability=region_capability,
        freshness=freshness,
        kb=kb,
    )
