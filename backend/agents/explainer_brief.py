"""Deterministic facts and wording for a payment's card choice."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from agents.models import KernelResult
from core.currency import minor_units_per_major
from core.db import KnowledgeBase
from core.loyalty.catalog_loader import load_bank_transfer_rates, load_loyalty_reference_catalog
from core.models import LineAssignment
from core.optimizer.wording import card_name, where, whole_amount

Outcome = Literal["gain", "extra_cost", "even"]


@dataclass(frozen=True)
class PaymentFacts:
    line_id: str
    category: str
    card_id: str
    runner_up_card_id: str | None
    outcome: Outcome
    runner_up_outcome: Outcome | None
    tie: bool
    has_offer: bool
    values: dict[str, str]


def _outcome(minor: int, currency: str) -> Outcome:
    if abs(minor) // minor_units_per_major(currency) == 0:
        return "even"
    return "gain" if minor > 0 else "extra_cost"


def payment_facts(assignment: LineAssignment, kb: KnowledgeBase | None) -> PaymentFacts | None:
    line = assignment.line
    if (
        not line.amount_minor
        or assignment.card_id == "cash_only"
        or kb is None
        or not kb.has_card(assignment.card_id)
    ):
        return None
    outcome = _outcome(assignment.benefit_minor, line.currency)
    values = {
        "item": line.label,
        "amount": whole_amount(line.amount_minor, line.currency),
        "card": card_name(kb.card(assignment.card_id)),
        "where": where(assignment.channel),
    }
    if outcome != "even":
        values[outcome] = whole_amount(abs(assignment.benefit_minor), line.currency)
    runner = assignment.runner_up
    runner_id = None
    runner_outcome = None
    tie = False
    if runner is not None and runner.card_id != assignment.card_id and kb.has_card(runner.card_id):
        runner_id = runner.card_id
        runner_outcome = _outcome(runner.benefit_minor, line.currency)
        tie = abs(runner.delta_minor) // minor_units_per_major(line.currency) == 0
        values["runner_up_card"] = card_name(kb.card(runner.card_id))
        if runner_outcome != "even":
            values[f"runner_up_{runner_outcome}"] = whole_amount(
                abs(runner.benefit_minor), line.currency
            )
        if not tie:
            values["difference"] = whole_amount(abs(runner.delta_minor), line.currency)
    return PaymentFacts(
        line.id,
        line.category.value,
        assignment.card_id,
        runner_id,
        outcome,
        runner_outcome,
        tie,
        bool(assignment.offers_applied),
        values,
    )


def payment_reason(assignment: LineAssignment, kb: KnowledgeBase | None) -> str:
    facts = payment_facts(assignment, kb)
    if facts is None:
        return ""
    values = facts.values
    text = f"Use {values['card']} {values['where']}. "
    if facts.outcome == "gain":
        text += f"It gives back about {values['gain']}."
    elif facts.outcome == "extra_cost":
        text += f"Its fees come to about {values['extra_cost']} more than its rewards."
    else:
        text += "Its rewards and fees about cancel out."
    if facts.runner_up_card_id is not None:
        if facts.tie:
            text += f" {values['runner_up_card']} would come out about the same."
        else:
            text += (
                f" {values['runner_up_card']} would leave you about "
                f"{values['difference']} worse off."
            )
    return text


EXPLAINER_PROMPT_VERSION = "explainer.v1"
MAX_PAYMENTS_SENT = 12


class PaymentNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payment: str = Field(max_length=12)
    text: str = Field(max_length=400)


class CardStory(BaseModel):
    no_transport_retry: ClassVar[bool] = True
    model_config = ConfigDict(extra="forbid")
    overview: str = Field(max_length=600)
    payments: list[PaymentNote]


@dataclass(frozen=True)
class ExplainerBrief:
    system: str
    user_prompt: str
    payments: dict[str, PaymentFacts]
    overview_values: dict[str, str]
    overall: Literal["lower", "higher", "same"]
    forbidden_names: tuple[str, ...]


@dataclass(frozen=True)
class RenderedStory:
    overview: str
    reasons: dict[str, str]


class StoryRejected(ValueError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def build_explainer_brief(kernel: KernelResult, kb: KnowledgeBase | None) -> ExplainerBrief | None:
    assignments = sorted(
        kernel.optimizer_result.assignments, key=lambda a: (-a.line.amount_minor, a.line.id)
    )
    priced = [(a, f) for a in assignments if (f := payment_facts(a, kb)) is not None][
        :MAX_PAYMENTS_SENT
    ]
    if not priced or kb is None:
        return None
    payments: dict[str, PaymentFacts] = {}
    letters: dict[str, str] = {}
    chosen: set[str] = set()
    lines = [
        "<payments>",
        "id | kind of spending | card | where to pay | result | bank offer used | "
        "runner-up card | runner-up result | blanks you may use",
    ]
    for index, (assignment, fact) in enumerate(priced, 1):
        short = f"L{index}"
        payments[short] = fact
        for card in (fact.card_id, fact.runner_up_card_id):
            if card is not None and card not in letters:
                letters[card] = chr(ord("A") + len(letters))
        chosen.add(fact.card_id)
        runner_result = "-"
        if fact.runner_up_card_id:
            runner_result = (
                "about the same"
                if fact.tie
                else {"gain": "gain, but less", "extra_cost": "extra cost", "even": "even"}[
                    fact.runner_up_outcome or "even"
                ]
            )
        lines.append(
            " | ".join(
                (
                    short,
                    fact.category,
                    letters[fact.card_id],
                    where(assignment.channel),
                    fact.outcome.replace("_", " "),
                    "yes" if fact.has_offer else "no",
                    letters[fact.runner_up_card_id] if fact.runner_up_card_id else "none",
                    runner_result,
                    ", ".join(fact.values),
                )
            )
        )
    opt = kernel.optimizer_result
    currency = priced[0][0].line.currency
    overview_values = {
        "trip_cost": whole_amount(opt.gross_minor, currency),
        "cost_after_rewards": whole_amount(opt.effective_cost_minor, currency),
    }
    for card, letter in letters.items():
        if card in chosen:
            overview_values[f"card_{letter.lower()}"] = card_name(kb.card(card))
    diff = (opt.effective_cost_minor // minor_units_per_major(currency)) - (
        opt.gross_minor // minor_units_per_major(currency)
    )
    overall: Literal["lower", "higher", "same"] = (
        "lower" if diff < 0 else "higher" if diff > 0 else "same"
    )
    lines.extend(
        (
            "</payments>",
            "<overview>",
            f"after rewards and fees the trip costs: {overall}",
            "blanks you may use: " + ", ".join(overview_values),
            "</overview>",
            "Write the overview and one note for each payment.",
        )
    )
    names = {
        name for card in kb.cards() for name in (card.name, card.issuer, card_name(card)) if name
    }
    names.update(p.name for p in kb.programs())
    names.update(p.name for p in load_loyalty_reference_catalog().programs)
    names.update(p.name for p in load_bank_transfer_rates().programs)
    return ExplainerBrief(
        (Path(__file__).parent / "prompts" / "explainer.v1.md").read_text(),
        "\n".join(lines),
        payments,
        overview_values,
        overall,
        tuple(sorted(names)),
    )


_BLANK = re.compile(r"\{\{([a-z_]+)\}\}")
_NUMBER_WORD = re.compile(
    r"\b(?:three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakhs?|crores?|million|percent|per\s+cent|half|double|triple|twice)\b",
    re.I,
)
_PROMISE = re.compile(r"\bguarantee(?:d)?\b", re.I)
_FALSE_SAVING = re.compile(r"\b(?:save|saves|saving|savings|gain|gains|profit)\b", re.I)


def render_story(story: CardStory, brief: ExplainerBrief) -> RenderedStory:
    if [p.payment for p in story.payments] != list(brief.payments):
        raise StoryRejected("payments")
    texts = [(story.overview, brief.overview_values, None)] + [
        (p.text, brief.payments[p.payment].values, brief.payments[p.payment])
        for p in story.payments
    ]
    stripped: list[str] = []
    for text, values, _ in texts:
        if any(match.group(1) not in values for match in _BLANK.finditer(text)):
            raise StoryRejected("blank")
        plain = _BLANK.sub("", text)
        if "{" in plain or "}" in plain:
            raise StoryRejected("blank")
        stripped.append(plain)
    for text in stripped:
        if any(
            unicodedata.category(c).startswith("N") or unicodedata.category(c) == "Sc" or c == "%"
            for c in text
        ):
            raise StoryRejected("number")
    if any(_NUMBER_WORD.search(text) for text in stripped):
        raise StoryRejected("number_word")
    for text in stripped:
        if any(
            re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text)
            for name in brief.forbidden_names
        ):
            raise StoryRejected("name")
        if _PROMISE.search(text):
            raise StoryRejected("promise")
    for text, _, facts in texts[1:]:
        if "{{card}}" not in text or (
            "{{runner_up_card}}" in text
            and text.index("{{runner_up_card}}") < text.index("{{card}}")
        ):
            raise StoryRejected("card")
        assert facts is not None
        if facts.outcome != "even" and "{{" + facts.outcome + "}}" not in text:
            raise StoryRejected("outcome")
    for plain, (_, _, facts) in zip(stripped, texts, strict=True):
        if (
            (facts is None and brief.overall == "higher")
            or (facts is not None and facts.outcome == "extra_cost")
        ) and _FALSE_SAVING.search(plain):
            raise StoryRejected("false_saving")

    def fill(text: str, values: dict[str, str]) -> str:
        return " ".join(_BLANK.sub(lambda m: values[m.group(1)], text).split())

    return RenderedStory(
        fill(story.overview, brief.overview_values),
        {
            brief.payments[p.payment].line_id: fill(p.text, brief.payments[p.payment].values)
            for p in story.payments
        },
    )
