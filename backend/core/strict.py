"""Whole numbers arrive as whole numbers.

Pydantic turns ``true``, ``1.0`` and ``"15"`` into integers. For money, points, versions and
counts that hides a caller's mistake, so request bodies built on :class:`WholeNumbers` refuse
them. The check walks the declared types, so it also covers models nested in the body,
including the frozen kernel models, without changing those.
"""

from __future__ import annotations

import types
from collections.abc import Iterable
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, model_validator
from pydantic_core import PydanticCustomError

# The largest integer JavaScript holds exactly; past it a browser silently changes the amount.
MAX_SAFE_INTEGER = 2**53 - 1


def _fits_branch(model: type[BaseModel], value: dict[Any, Any]) -> bool:
    """Whether a union member's fixed fields (its ``kind``) agree with this value."""
    return all(
        name not in value or value[name] in get_args(field.annotation)
        for name, field in model.model_fields.items()
        if get_origin(field.annotation) is Literal
    )


def _loose(annotation: Any, value: Any) -> str | None:
    """The problem with ``value``: not a whole number, or one a browser would round. Or None."""
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is Annotated:
        return _loose(args[0], value)
    if origin in (Union, types.UnionType):
        branches = [a for a in args if a is not type(None)]
        if isinstance(value, dict):
            models = [a for a in branches if isinstance(_plain(a), type)]
            fitting = [a for a in models if _accepts(a, value)]
            branches = fitting or branches
        found = [_loose(a, value) for a in branches]
        return found[0] if found and all(found) else None
    if annotation is int:
        if isinstance(value, (bool, float, str)):
            return "int_type"
        too_large = isinstance(value, int) and abs(value) > MAX_SAFE_INTEGER
        return "int_too_large" if too_large else None
    if isinstance(value, dict):
        if origin is dict and len(args) == 2:
            return _first(_loose(args[1], item) for item in value.values())
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return _first(
                _loose(field.annotation, value[key])
                for name, field in annotation.model_fields.items()
                for key in {name, field.alias or name}
                if key in value
            )
    if isinstance(value, (list, tuple)) and origin in (list, tuple, set, frozenset) and args:
        return _first(_loose(args[0], item) for item in value)
    return None


def _first(problems: Iterable[str | None]) -> str | None:
    return next((p for p in problems if p is not None), None)


def _plain(annotation: Any) -> Any:
    return get_args(annotation)[0] if get_origin(annotation) is Annotated else annotation


def _accepts(annotation: Any, value: dict[Any, Any]) -> bool:
    model = _plain(annotation)
    return (
        isinstance(model, type)
        and issubclass(model, BaseModel)
        and set(value) <= set(model.model_fields)
        and _fits_branch(model, value)
    )


def whole_numbers_only(annotation: Any, value: Any) -> Any:
    """``value`` unchanged, or a validation error if one of its integers is not a plain one."""
    problem = _loose(annotation, value)
    if problem == "int_type":
        raise PydanticCustomError("int_type", "Every amount and count should be a whole number")
    if problem is not None:
        raise PydanticCustomError(
            "less_than_equal", "Every amount and count should be at most 9007199254740991"
        )
    return value


class WholeNumbers(BaseModel):
    """Base for request bodies: integer fields accept JSON integers only."""

    @model_validator(mode="before")
    @classmethod
    def _whole_numbers_only(cls, value: Any) -> Any:
        return whole_numbers_only(cls, value)
