"""Process-wide UI loop dispatcher registration and helpers."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

_lock = threading.RLock()
_dispatcher: Callable[[Callable[[], None]], None] | None = None
_thread_id: int | None = None
_owner: Any = None


def set_ui_dispatcher(
    dispatcher: Callable[[Callable[[], None]], None] | None,
    thread_id: int | None = None,
    *,
    owner: Any = None,
) -> None:
    """Install (or clear with ``None``) the active native UI loop enqueue function."""
    global _dispatcher, _thread_id, _owner
    with _lock:
        _dispatcher = dispatcher
        _thread_id = thread_id if dispatcher is not None else None
        _owner = owner if dispatcher is not None else None


def clear_ui_dispatcher(*, owner: Any = None) -> None:
    """Clear the dispatcher; when ``owner`` is given, only clear its registration."""
    global _dispatcher, _thread_id, _owner
    with _lock:
        if owner is not None and _owner is not owner:
            return
        _dispatcher = None
        _thread_id = None
        _owner = None


def get_ui_dispatcher() -> Callable[[Callable[[], None]], None] | None:
    with _lock:
        return _dispatcher


def get_ui_thread_id() -> int | None:
    with _lock:
        return _thread_id


def is_ui_thread() -> bool:
    with _lock:
        return _thread_id is not None and threading.get_ident() == _thread_id


def run_on_ui(fn: Callable[[], Any]) -> None:
    """Run ``fn`` on the native UI worker loop when one is active.

    Calls already on the UI worker thread, or with no native loop registered,
    execute inline immediately. Background callers enqueue non-blockingly.
    """
    with _lock:
        dispatcher = _dispatcher
        thread_id = _thread_id
    if dispatcher is None or (
        thread_id is not None and threading.get_ident() == thread_id
    ):
        fn()
        return
    dispatcher(fn)


dispatch_on_ui = run_on_ui

__all__ = [
    "clear_ui_dispatcher",
    "dispatch_on_ui",
    "get_ui_dispatcher",
    "get_ui_thread_id",
    "is_ui_thread",
    "run_on_ui",
    "set_ui_dispatcher",
]
