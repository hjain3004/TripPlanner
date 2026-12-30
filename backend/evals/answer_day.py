"""The shared test trips start in October and November 2026; their answers are given before."""

from __future__ import annotations

from datetime import UTC, datetime

from api import conversation
from planning.answers import InterviewAnswer

ANSWER_DAY = datetime(2026, 9, 1, tzinfo=UTC)
_typed_answer = conversation._typed_answer


def typed_answer(body: conversation.AnswerRequest, *, now: datetime) -> InterviewAnswer:
    return _typed_answer(body, now=min(now, ANSWER_DAY))
