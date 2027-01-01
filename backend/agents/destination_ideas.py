"""Real places that fit a wish, when the traveler did not say where to go (part of intake).

"Somewhere warm and quiet in March" names no place. The model suggests up to three real
towns or cities that fit; each is found in the world place list, and only places found
there are offered. The traveler picks one. This is part of intake: it reads the request,
and it never prices or plans anything.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from agents.models import DestinationIdea
from agents.places import place_name, prepared_names, what_place
from gateway.catalog import world
from gateway.catalog.regions import get_region

IDEAS_NODE = "intake_ideas"
MOST_IDEAS = 3


class _Idea(BaseModel):
    place: str = Field(min_length=1, max_length=80)
    country: str = Field(default="", max_length=60)
    why: str = Field(default="", max_length=200)


class IdeasReply(BaseModel):
    ideas: list[_Idea] = Field(default_factory=list, max_length=6)


IDEAS_SYSTEM = (
    "A traveler described a trip without naming where to go. Suggest up to three real towns or "
    "cities that fit what they asked for: the season, the weather, the feel, the things to do, "
    "the budget and how far they are willing to travel. Each must be one town or city a person "
    "can stay in, not a country or a large region. Give its usual English name, its country, "
    "and one short sentence on why it fits, in plain words. Say nothing about prices or "
    "points. Reply with JSON only."
)


def names_a_destination(raw_request: str, destination: str | None) -> bool:
    """Whether the request itself names the destination a reading of it came back with."""
    if not destination:
        return False
    text = world.fold(raw_request)
    words = set(re.findall(r"[a-z0-9]+", text))
    if destination.casefold() in words:
        return True
    region = get_region(destination)
    if region is not None and world.fold(region.city_name) in text:
        return True
    return any(name in text for name, code in prepared_names().items() if code == destination)


def resolve_ideas(reply: IdeasReply, origin: str | None) -> list[DestinationIdea]:
    """The suggested places that exist in the world place list, as places to offer."""
    ideas: list[DestinationIdea] = []
    for idea in reply.ideas:
        asked = f"{idea.place}, {idea.country}" if idea.country else idea.place
        code = what_place(asked).code or what_place(idea.place).code
        if code is None or code == origin or any(known.code == code for known in ideas):
            continue
        region = get_region(code)
        name = region.label if region is not None else place_name(code)
        ideas.append(DestinationIdea(code=code, name=name, why=idea.why.strip()))
        if len(ideas) == MOST_IDEAS:
            break
    return ideas


def ideas_prompt(raw_request: str, origin: str | None) -> str:
    user = f"Request:\n{raw_request}"
    if origin:
        user += f"\n\nThe trip starts from {place_name(origin)}."
    return user


def ideas_question(ideas: list[DestinationIdea]) -> str:
    """The question a traveler sees with the places to choose from."""
    if not ideas:
        return (
            "Where would you like to go? Name a town or city, or describe the trip in more "
            "detail so we can suggest some."
        )
    names = "; ".join(idea.name for idea in ideas)
    return f"Where would you like to go? These places fit what you asked for: {names}."
