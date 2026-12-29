from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pywing.ui.protocol import EventType


@dataclass(frozen=True)
class UiEvent:
    type: EventType
    node: int
    sequence: int
    detail: int = 0
    value: Any = None


@dataclass(frozen=True)
class KeyEvent:
    key: int
    modifiers: int
    repeat: bool = False


@dataclass(frozen=True)
class ScrollEvent:
    x: float
    y: float


@dataclass(frozen=True)
class PointerEvent:
    x: float
    y: float
    button: int
    modifiers: int
    phase: str
