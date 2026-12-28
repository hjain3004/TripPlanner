"""A chain hotel says which program it belongs to, and what another booking site gives up."""

from __future__ import annotations

from pathlib import Path

import pytest

from agents.hotel_loyalty import hotel_loyalty_note
from evals.test_gateway_pipeline_wiring import _seeded_kb
from evals.test_group_prices import _hotels, _saved_answer
from gateway.travel.contracts import HotelQuote, TravelerMix
from gateway.travel.price_scope import hotel_price_scope


def _quote(name: str, *, currency: str = "INR", total_minor: int = 86_50_000) -> HotelQuote:
    found = _hotels(_saved_answer(), TravelerMix(adults=2))[0]
    return found.model_copy(update={"name": name, "currency": currency, "total_minor": total_minor})


@pytest.mark.parametrize(
    ("name", "program"),
    [
        ("Taj Mahal Palace", "Taj InnerCircle / Tata NeuPass"),
        ("ITC Maurya", "ITC Hotels / Club ITC"),
        ("Novotel Singapore on Stevens", "Accor ALL"),
        ("JW Marriott Singapore South Beach", "Marriott Bonvoy"),
        ("Grand Hyatt Singapore", "World of Hyatt"),
    ],
)
def test_a_chain_hotel_names_its_program(tmp_path: Path, name: str, program: str) -> None:
    quote = _quote(name)
    note = hotel_loyalty_note(quote, scope=hotel_price_scope(quote), kb=_seeded_kb(tmp_path))
    assert note is not None
    assert note.program_name == program
    assert note.needs_verification is True
    assert note.source_url is not None
    assert "usually earns none of these points" in note.message


def test_the_points_given_up_use_whole_number_math(tmp_path: Path) -> None:
    # ₹86,500 is $1,000 at the seeded 86.50, and Hyatt gives 5 points for each dollar.
    quote = _quote("Grand Hyatt Singapore")
    note = hotel_loyalty_note(quote, scope=hotel_price_scope(quote), kb=_seeded_kb(tmp_path))
    assert note is not None and note.direct_points == 5_000
    assert "about 5,000 points" in note.message


def test_no_points_are_claimed_without_an_exchange_rate(tmp_path: Path) -> None:
    quote = _quote("Grand Hyatt Singapore", currency="CHF")
    note = hotel_loyalty_note(quote, scope=hotel_price_scope(quote), kb=_seeded_kb(tmp_path))
    assert note is not None and note.direct_points is None
    assert "Compare the price on the hotel's own site." in note.message


def test_an_independent_hotel_says_nothing(tmp_path: Path) -> None:
    quote = _quote("Chinatown Heritage Stay")
    scope = hotel_price_scope(quote)
    assert hotel_loyalty_note(quote, scope=scope, kb=_seeded_kb(tmp_path)) is None
