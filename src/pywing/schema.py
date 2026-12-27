"""Dataclass-based schema declarations for typed IPC."""

from __future__ import annotations

import dataclasses
from typing import TypeVar

T = TypeVar("T", bound=type)


def schema(cls: T) -> T:
    """Declare a dataclass schema using standard dataclass fields and defaults."""
    if not isinstance(cls, type):
        raise TypeError("@schema must decorate a class")
    if dataclasses.is_dataclass(cls):
        raise TypeError("@schema cannot be applied to an existing dataclass")
    result = dataclasses.dataclass(cls)
    result.__pywing_schema__ = True  # type: ignore[attr-defined]
    return result  # type: ignore[return-value]
