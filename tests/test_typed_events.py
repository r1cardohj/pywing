from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, Field, ValidationError

import pywing
from pywing.typed_events import (
    _EVENTS,
    TypedEvent,
    TypedIpcError,
    get_typed_events,
    typed_event,
)


class ProgressPayload(BaseModel):
    done: int = Field(ge=0)
    total: int = Field(gt=0)
    label: str = "work"


@dataclass
class NotePayload:
    note_id: str
    title: str


class Mode(str, Enum):
    FAST = "fast"
    SLOW = "slow"


@pytest.fixture(autouse=True)
def isolate_event_registry():
    saved = dict(_EVENTS)
    try:
        yield
    finally:
        _EVENTS.clear()
        _EVENTS.update(saved)


def test_top_level_exports() -> None:
    assert pywing.typed_event is typed_event
    assert pywing.TypedEvent is TypedEvent
    assert "typed_event" in pywing.__all__ and "TypedEvent" in pywing.__all__


@pytest.mark.parametrize(
    "bad_name",
    ["", " leading", "trailing ", "pywing:internal", "close-requested", "updater-event", "line\nbreak"],
)
def test_event_name_validation(bad_name: str) -> None:
    with pytest.raises(ValueError):
        typed_event(bad_name, ProgressPayload)


def test_duplicate_declaration_idempotent_and_type_conflict_rejected() -> None:
    a = typed_event("test.progress", ProgressPayload)
    b = typed_event("test.progress", ProgressPayload)
    assert a is b
    assert get_typed_events()["test.progress"] is a

    class Other(BaseModel):
        x: str

    with pytest.raises(TypedIpcError, match="already declared"):
        typed_event("test.progress", Other)


def test_emit_validates_and_serializes_payload(monkeypatch) -> None:
    sent: list[tuple] = []

    def fake_emit(name, payload, *, window=None, hwnd=None):
        sent.append((name, payload, window, hwnd))
        return True

    monkeypatch.setattr("pywing.typed_events._bridge_emit", fake_emit)
    ev = typed_event("test.progress2", ProgressPayload)

    # Accepts a plain dict and validates/serializes to wire dict.
    assert ev.emit({"done": 3, "total": 10}, window=42) is True
    assert sent[-1] == ("test.progress2", {"done": 3, "total": 10, "label": "work"}, 42, None)

    # Accepts an existing BaseModel instance and broadcasts by default.
    assert ev.broadcast(ProgressPayload(done=10, total=10)) is True
    assert sent[-1][2] is None
    assert sent[-1][1]["done"] == 10

    # Invalid payload raises before anything is sent.
    before = len(sent)
    with pytest.raises(ValidationError):
        ev.emit({"done": -5, "total": 10})
    assert len(sent) == before


def test_dataclass_and_any_payload_serialization(monkeypatch) -> None:
    sent: list[tuple] = []
    monkeypatch.setattr(
        "pywing.typed_events._bridge_emit",
        lambda name, payload, *, window=None, hwnd=None: sent.append((name, payload, hwnd)) or False,
    )

    ev = typed_event("test.note", NotePayload)
    ok = ev.emit({"note_id": "n1", "title": "hello"})
    assert ok is False  # underlying _bridge_emit False propagates (no host attached)
    assert sent[-1] == ("test.note", {"note_id": "n1", "title": "hello"}, None)

    any_ev = typed_event("test.any", Any)
    any_ev.emit({"path": Path("a/b"), "mode": Mode.FAST})
    assert sent[-1][1]["path"] == str(Path("a/b"))
    assert sent[-1][1]["mode"] == "fast"


def test_typed_event_delivers_through_real_event_emitter():
    from pywing.events import EMITTER

    captured = []
    EMITTER.set_transport(lambda target, msg: captured.append((target, msg)))
    try:
        ev = typed_event("real-emitter-check", ProgressPayload)
        assert ev.emit({"done": 1, "total": 4}) is True
        assert ev.emit({"done": 2, "total": 4}, window=77) is True
    finally:
        EMITTER.set_transport(None)
    assert captured == [
        (None, {"event": "real-emitter-check", "payload": {"done": 1, "total": 4, "label": "work"}}),
        (77, {"event": "real-emitter-check", "payload": {"done": 2, "total": 4, "label": "work"}}),
    ]
