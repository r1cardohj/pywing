"""Typed event declarations for Python-to-frontend events (``typed_event``).

A ``TypedEvent`` pairs an event name with a payload annotation. Calling
``TypedEvent.emit(payload)`` converts and serializes the payload before handing
it to the normal ``pywing.emit`` transport, and ``pyw types`` collects declared
events to generate a typed ``events`` object on the frontend.
"""

from __future__ import annotations

import inspect
import threading
from pathlib import Path
from typing import Any, Generic, TypeVar

from pywing.events import emit as _bridge_emit
from pywing.type_rules import TypedIpcError, prepare_type_hints
from pywing.typed_ipc import convert_value, to_wire

T = TypeVar("T")

RESERVED_EVENT_NAMES = frozenset(
    {"close-requested", "updater-event", "second-instance", "pywing-ready"}
)
RESERVED_EVENT_PREFIX = "pywing:"

_EVENTS_LOCK = threading.RLock()
_EVENTS: dict[str, "TypedEvent[Any]"] = {}


def _validate_event_name(name: Any) -> str:
    if not isinstance(name, str) or not name or name != name.strip():
        raise ValueError("typed event name must be a non-empty, trimmed string")
    if len(name) > 200 or any(ord(ch) < 32 for ch in name):
        raise ValueError(f"invalid characters or length in typed event name: {name!r}")
    if name.startswith(RESERVED_EVENT_PREFIX):
        raise ValueError(
            f"event names starting with {RESERVED_EVENT_PREFIX!r} are reserved for pywing: {name!r}"
        )
    if name in RESERVED_EVENT_NAMES:
        raise ValueError(f"event name {name!r} is reserved by pywing")
    return name


def _type_key(tp: Any) -> tuple[str, str]:
    if isinstance(tp, type):
        return (tp.__module__, tp.__qualname__)
    return ("generic", repr(tp))


def _caller_location() -> tuple[str, int] | tuple[None, None]:
    this_file = Path(__file__).resolve()
    frame = inspect.currentframe()
    try:
        frame = frame.f_back if frame else None
        while frame is not None:
            try:
                filename = Path(frame.f_code.co_filename).resolve()
            except OSError:
                filename = None
            if filename != this_file:
                if filename is not None:
                    return str(filename), frame.f_lineno
                return None, None
            frame = frame.f_back
        return None, None
    finally:
        del frame


def _serialize_payload(tp: Any, payload: Any) -> Any:
    if tp is Any or tp is inspect.Parameter.empty:
        return to_wire(payload)
    return to_wire(convert_value(tp, payload))


class TypedEvent(Generic[T]):
    """A named event with a declared payload type (declare via ``typed_event``)."""

    def __init__(self, name: str, payload_type: Any = Any) -> None:
        self._name = _validate_event_name(name)
        self._payload_type: Any = payload_type
        self._source_file, self._source_line = _caller_location()

    @property
    def name(self) -> str:
        return self._name

    @property
    def payload_type(self) -> Any:
        return self._payload_type

    def emit(
        self,
        payload: T,
        *,
        window: int | None = None,
        hwnd: int | None = None,
    ) -> bool:
        """Validate/serialize payload and send to one window or all windows.

        Returns ``False`` when no window host is attached (same contract as
        ``pywing.emit``); payloads that cannot be converted raise
        ``CommandValidationError`` before anything is sent.
        """
        wire_payload = _serialize_payload(self._payload_type, payload)
        return _bridge_emit(self._name, wire_payload, window=window, hwnd=hwnd)

    def broadcast(self, payload: T) -> bool:
        """Send payload to every open window (equivalent to ``emit(payload)``)."""
        return self.emit(payload)


def typed_event(name: str, payload_type: Any = Any) -> TypedEvent[Any]:
    """Declare (or re-declare idempotently on module reload) a typed event.

    Re-declaring the same name with a compatible payload type returns the
    existing ``TypedEvent`` instance so hot reloads or repeated test imports do
    not fail; declaring it with a different payload type raises ``TypedIpcError``.
    """
    checked = _validate_event_name(name)
    current_frame = inspect.currentframe()
    frame = current_frame.f_back if current_frame is not None else None
    localns = dict(frame.f_locals) if frame is not None else {}
    prepare_type_hints(payload_type, localns=localns)
    key = _type_key(payload_type)
    with _EVENTS_LOCK:
        existing = _EVENTS.get(checked)
        if existing is not None:
            if _type_key(existing.payload_type) != key:
                raise TypedIpcError(
                    f"typed event {checked!r} already declared with payload type "
                    f"{existing.payload_type!r}; cannot redeclare with {payload_type!r}"
                )
            return existing
        event: TypedEvent[Any] = TypedEvent(checked, payload_type)
        _EVENTS[checked] = event
        return event


def get_typed_events() -> dict[str, TypedEvent[Any]]:
    with _EVENTS_LOCK:
        return dict(_EVENTS)
