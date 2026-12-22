from collections.abc import Mapping

from core.db import KnowledgeBase
from core.models import LoyaltyProgram, TransferBonus, TransferPlan
from core.optimizer.wording import card_name, rupees


def point_names(kb: KnowledgeBase) -> dict[str, str]:
    """Names a traveler knows for the ids used in transfer steps."""
    return {
        **{card.id: f"{card_name(card)} points" for card in kb.cards()},
        **{program.id: program.name for program in kb.programs()},
    }


def _name(program_id: str, names: Mapping[str, str]) -> str:
    return names.get(program_id) or f"{program_id.replace('-', ' ').title()} points"


def _people(count: int) -> str:
    return "1 traveler" if count == 1 else f"{count} travelers"


def _usual_time(hours: int) -> str:
    return "usually at once" if hours == 0 else f"usually {hours} hours"


def _fees(minor: int, currency: str) -> str:
    if currency == "INR" and minor % 100 == 0:
        return rupees(minor)
    from core.awards.buy_points import minor_units_per_major  # that package imports this one

    per_major = minor_units_per_major(currency)
    whole, part = divmod(minor, per_major)
    decimals = f".{part:0{len(str(per_major)) - 1}d}" if per_major > 1 else ""
    return f"{currency} {whole:,}{decimals}"


def build_checklist(
    plan: TransferPlan,
    program: LoyaltyProgram,
    bonuses: dict[str, TransferBonus],
    names: Mapping[str, str] | None = None,
) -> list[str]:
    names = names or {}
    url = program.booking_url or "the loyalty program's official site"
    rows = [
        (
            "VERIFY (blocking): Confirm "
            f"{plan.award.cabin} award space for {_people(plan.travelers)} from "
            f"{plan.award.origin} to {plan.award.destination} for your selected dates at {url}. "
            "Do NOT transfer until you can see the seats. Transfers are irreversible."
        )
    ]
    if any(step.transfer_time_hours_max > 0 for step in plan.steps):
        rows.append(
            "Warning: award space can disappear during a non-instant transfer; "
            "prefer an instant path when the value gap is small."
        )
    for step in plan.steps:
        bonus = bonuses.get(step.bonus_applied or "")
        suffix = (
            f"; includes a transfer bonus that ends on {bonus.valid_to.isoformat()}"
            if bonus is not None
            else ""
        )
        rows.append(
            f"Transfer {step.amount_source:,} {_name(step.from_id, names)} to get "
            f"{step.amount_dest:,} in {_name(step.to_id, names)} "
            f"({_usual_time(step.transfer_time_hours_typical)}, "
            f"up to {step.transfer_time_hours_max} hours{suffix})."
        )
    rows.append(
        f"Book on {program.name} for "
        f"{plan.award.miles_cost:,} miles per person ({_people(plan.travelers)}) plus "
        f"{_fees(plan.total_fees_minor, plan.award.fees_currency)} in taxes and fees."
    )
    if plan.leftover_miles:
        rows.append(f"{plan.leftover_miles:,} miles will be left over in {program.name}.")
    rows.append(
        f"Award prices last checked on {plan.award.provenance.last_verified.isoformat()}; "
        "award availability is never guaranteed by this tool."
    )
    return rows
