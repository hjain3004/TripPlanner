"""Public, optional handoff for the deterministic Japan demonstration."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from core.models import Provenance


class JapanFactEvidence(BaseModel):
    kind: Literal["sample_price", "card", "earning_rule", "valuation", "offer", "forex"]
    fact_id: str
    description: str
    provenance: Provenance


class JapanSampleStop(BaseModel):
    stop_id: str
    date: date
    title: str
    place: str
    itinerary_poi_id: str
    payment_line_id: str | None = None
    payment_state: Literal["payable", "included", "free", "cash_only", "guidance_unavailable"]
    evidence: list[JapanFactEvidence] = Field(default_factory=list)


class JapanSampleContext(BaseModel):
    label: str
    wallet_card_ids: list[str]
    optimization_objective: str
    currency: str
    stops: list[JapanSampleStop]
