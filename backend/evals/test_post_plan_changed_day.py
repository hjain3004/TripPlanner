"""A changed day stays a good day, and the plan's notes follow the change (no AI model)."""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import pytest

from agents.models import FinalReport
from agents.no_model import NO_MODEL_CAVEAT, RULE_CHECK_CAVEAT, DeterministicLLMClient
from agents.pipeline import run_pipeline
from agents.post_plan_execution import (
    recompute_confirmed_edit,
    refresh_provider_inventory,
    replan_scoped_itinerary,
    spec_for_brief,
)
from api.confirmed_planning import build_travel_service
from core.db import SEEDS_DIR, KnowledgeBase, load_kb, seed_database
from core.models import TimezoneAwareHours
from core.trip_models import DraftItinerary, ItineraryDay, RemoveItem
from evals.cp4_support import START, make_brief
from planning.answers import DailyRhythmPayload, QuestionId
from planning.contracts import TripBrief
from planning.post_plan import (
    BriefPatch,
    PatchEntry,
    ProviderInvalidatingChange,
    ScopedItineraryReplan,
)

NOW = datetime(2026, 10, 24, 12, tzinfo=UTC)
SIGHTS = ["Old Fort", "River Garden", "Clay Museum", "Hill Temple", "Glass Gallery"]
FOOD = ["Noodle Hall", "Curry Corner", "Satay Street", "Dumpling House", "Kaya Kitchen"]
TAGS = {"Old Fort": "landmark", "River Garden": "nature", "Clay Museum": "museum",
        "Hill Temple": "culture", "Glass Gallery": "museum"}  # fmt: skip


@pytest.fixture
def kb(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> KnowledgeBase:
    """The built-in places plus made-up ones with no known hours, all close together."""
    monkeypatch.setattr("agents.retrieval.default_catalog_root", lambda: tmp_path)
    seed_database(SEEDS_DIR, tmp_path / "kb.sqlite")
    loaded = copy.copy(load_kb(tmp_path / "kb.sqlite"))
    base = loaded._pois[0]
    loaded._pois = [
        *loaded._pois,
        *(
            base.model_copy(
                update={
                    "id": f"t-{name.lower().replace(' ', '-')}",
                    "name": name,
                    "tags": [TAGS.get(name, "food")],
                    "price_minor": 0,
                    "open_hours": TimezoneAwareHours(
                        timezone="Asia/Singapore", regular_hours={}, closed_dates=[]
                    ),
                }
            )
            for name in [*SIGHTS, *FOOD]
        ),
    ]
    return loaded


@pytest.fixture
def report(kb: KnowledgeBase, tmp_path: Path) -> FinalReport:
    done = run_pipeline(
        raw_request="DEL to SIN, 2026-11-01 to 2026-11-05, 2 travelers, food",
        kb=kb,
        llm=DeterministicLLMClient(),
        booking_date=date(2026, 10, 24),
        trace_dir=tmp_path / "traces",
    ).report
    assert done is not None
    return done


def names(kb: KnowledgeBase, day: ItineraryDay) -> list[str]:
    by_id = {poi.id: poi.name for poi in kb._pois}
    return [by_id[item.poi_id] for item in day.items]


def is_food(name: str) -> bool:
    return name in FOOD or name == "Maxwell Food Centre"


def pace_patch(pace: Literal["relaxed", "packed"]) -> BriefPatch:
    rhythm = make_brief().daily_rhythm
    assert rhythm is not None
    return BriefPatch(
        entries=[
            PatchEntry(
                question_id=QuestionId.DAILY_RHYTHM,
                payload=rhythm.model_copy(update={"pace": pace}),
            )
        ]
    )


def change_day(
    kb: KnowledgeBase,
    report: FinalReport,
    index: int,
    *,
    brief: TripBrief | None = None,
    **ask: Any,
) -> FinalReport:
    action = ScopedItineraryReplan(
        scope="dates", affected_dates=[report.itinerary.days[index].date], **ask
    )
    return replan_scoped_itinerary(
        report, action, brief=brief or make_brief(), kb=kb, now=NOW
    ).report


def test_a_lighter_day_keeps_a_sight_and_a_meal_it_already_had(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    before = names(kb, report.itinerary.days[1])
    assert len(before) == 3
    lighter = change_day(kb, report, 1, patch=pace_patch("relaxed"))
    after = names(kb, lighter.itinerary.days[1])
    assert len(after) == 2
    assert set(after) < set(before)
    assert sorted(map(is_food, after)) == [False, True]


def test_asking_again_leaves_one_sight_and_never_an_empty_day(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    for expected in (2, 1, 1):
        report = change_day(kb, report, 1, patch=pace_patch("relaxed"))
        assert len(report.itinerary.days[1].items) == expected
    assert not is_food(names(kb, report.itinerary.days[1])[0])


def test_a_more_relaxed_trip_keeps_every_day_and_only_drops_stops(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    action = ScopedItineraryReplan(
        scope="trip",
        affected_dates=[day.date for day in report.itinerary.days],
        patch=pace_patch("relaxed"),
    )
    rhythm = make_brief().daily_rhythm
    assert rhythm is not None
    brief = make_brief(daily_rhythm=rhythm.model_copy(update={"pace": "relaxed"}))
    slower = replan_scoped_itinerary(report, action, brief=brief, kb=kb, now=NOW).report
    for old, new in zip(report.itinerary.days, slower.itinerary.days, strict=True):
        assert len(new.items) == 2
        assert set(names(kb, new)) <= set(names(kb, old))


def test_a_busier_day_has_more_stops_and_repeats_nothing(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    report = change_day(kb, report, 0, patch=pace_patch("relaxed"))  # frees one place
    busier = change_day(kb, report, 1, patch=pace_patch("packed"))
    assert len(busier.itinerary.days[1].items) == 4
    everything = [item.poi_id for day in busier.itinerary.days for item in day.items]
    assert len(set(everything)) == len(everything)


def test_a_themed_day_works_when_the_traveler_has_no_pace_preference(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    brief = make_brief(
        daily_rhythm=DailyRhythmPayload(
            pace="no_preference",
            day_start="normal",
            evening_style="flexible",
            day_trip_appetite="none",
        )
    )
    assert spec_for_brief(report.trip_spec, brief).pace == "moderate"
    themed = change_day(kb, report, 1, brief=brief, day_theme="nature")
    assert len(themed.itinerary.days[1].items) >= 2


def stale_names(kb: KnowledgeBase, before: DraftItinerary, after: FinalReport) -> set[str]:
    def all_names(plan: DraftItinerary) -> set[str]:
        return {name for day in plan.days for name in names(kb, day)}

    gone = all_names(before) - all_names(after.itinerary)
    assert gone, "the change must remove something for this check to mean anything"
    return {name for name in gone if any(name in note for note in after.caveats)}


def assert_notes_fit(report: FinalReport) -> None:
    assert report.caveats.count(NO_MODEL_CAVEAT) == 1
    assert report.caveats.count(RULE_CHECK_CAVEAT) == 1
    for start in ("Opening hours are not known for", "No price is known for"):
        assert sum(note.startswith(start) for note in report.caveats) == 1


def test_notes_name_only_places_still_in_the_plan(kb: KnowledgeBase, report: FinalReport) -> None:
    assert_notes_fit(report)
    lighter = change_day(kb, report, 0, patch=pace_patch("relaxed"))
    assert stale_names(kb, report.itinerary, lighter) == set()
    assert_notes_fit(lighter)

    day = next(i for i, d in enumerate(lighter.itinerary.days) if len(d.items) == 3)
    removed = recompute_confirmed_edit(
        lighter,
        RemoveItem(day_index=day, poi_id=lighter.itinerary.days[day].items[0].poi_id),
        kb=kb,
        now=NOW,
    )
    assert stale_names(kb, lighter.itinerary, removed) == set()
    assert_notes_fit(removed)


def test_every_note_about_the_plan_is_replaced_not_repeated(
    kb: KnowledgeBase, report: FinalReport
) -> None:
    """Budget, diet and closed-day notes too: each appears once however often the plan changes."""
    spec = report.trip_spec.model_copy(
        update={"budget_minor": 1, "budget_currency": "INR", "dietary": ["vegan"]}
    )
    last = report.itinerary.days[3]
    closed = next(poi for poi in kb._pois if poi.id == last.items[0].poi_id)
    closed.open_hours.closed_dates.append(last.date.isoformat())
    brief = make_brief()
    assert brief.budget_and_objective is not None
    brief = make_brief(
        budget_and_objective=brief.budget_and_objective.model_copy(update={"budget_minor": 1}),
        hard_constraints=brief.hard_constraints.model_copy(
            update={"has_constraints": True, "dietary": ["vegan"]}
        ),
    )
    changed = report.model_copy(update={"trip_spec": spec})
    for index in (0, 1, 0):
        changed = change_day(kb, changed, index, brief=brief, patch=pace_patch("relaxed"))
        assert len(set(changed.caveats)) == len(changed.caveats)
    text = "\n".join(changed.caveats)
    for part in ("not checked for: vegan", "is closed on"):
        assert text.count(part) == 1
    # The page shows the overrun beside the totals, so it is a flag and not one more note.
    assert changed.over_budget is True
    assert "above the budget you stated" not in text


def test_new_dates_give_full_days_and_fresh_notes(kb: KnowledgeBase, report: FinalReport) -> None:
    essentials = make_brief().trip_essentials.model_copy(
        update={"start_date": START + timedelta(days=1), "end_date": START + timedelta(days=4)}
    )
    entry = PatchEntry(question_id=QuestionId.TRIP_ESSENTIALS, payload=essentials)
    moved = refresh_provider_inventory(
        report,
        ProviderInvalidatingChange(patch=BriefPatch(entries=[entry])),
        brief=make_brief(trip_essentials=essentials),
        retained_snapshot=None,
        kb=kb,
        now=NOW,
        inventory_service=build_travel_service(kb, plan_id="t:cp4", now=lambda: NOW),
        requested_domains={"flight", "hotel"},
    ).report
    assert [len(day.items) for day in moved.itinerary.days] == [3, 3, 3]
    assert stale_names(kb, report.itinerary, moved) == set()
    assert_notes_fit(moved)
