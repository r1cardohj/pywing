from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pywing.ui import protocol as p
from pywing.ui.async_bridge import schedule_awaitable
from pywing.ui.events import KeyEvent

logger = logging.getLogger(__name__)

_MODIFIER_BITS = p.MOD_SHIFT | p.MOD_CTRL | p.MOD_ALT

_MODIFIERS = {
    "ctrl": p.MOD_CTRL,
    "control": p.MOD_CTRL,
    "cmd": p.MOD_CTRL,
    "command": p.MOD_CTRL,
    "cmdorctrl": p.MOD_CTRL,
    "meta": p.MOD_CTRL,
    "shift": p.MOD_SHIFT,
    "alt": p.MOD_ALT,
    "option": p.MOD_ALT,
}

_NAMED_KEYS = {
    "escape": 27,
    "esc": 27,
    "enter": 13,
    "return": 13,
    "space": 32,
    "tab": 9,
    "backspace": 8,
    "delete": 46,
    "del": 46,
    "left": 37,
    "up": 38,
    "right": 39,
    "down": 40,
    "home": 36,
    "end": 35,
    "pageup": 33,
    "page_up": 33,
    "pagedown": 34,
    "page_down": 34,
    **{f"f{n}": 111 + n for n in range(1, 25)},
}


@dataclass(frozen=True)
class KeyChord:
    key: int
    modifiers: int


def parse_shortcut(text: str, *, allow_unmodified: bool = False) -> KeyChord:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("shortcut must be a non-empty string")
    parts = [part.strip() for part in text.split("+") if part.strip()]
    if not parts:
        raise ValueError(f"empty shortcut: {text!r}")

    modifiers = 0
    for part in parts[:-1]:
        bit = _MODIFIERS.get(part.lower())
        if bit is None:
            raise ValueError(f"unsupported shortcut modifier: {part!r}")
        modifiers |= bit

    key_part = parts[-1]
    key: int | None = None
    if len(key_part) == 1 and 32 <= ord(key_part) <= 126:
        key = ord(key_part.upper())
    else:
        key = _NAMED_KEYS.get(key_part.lower())
    if key is None:
        raise ValueError(f"unsupported shortcut key: {key_part!r}")

    if (
        not allow_unmodified
        and not (modifiers & (p.MOD_CTRL | p.MOD_ALT))
        and not (112 <= key <= 135)
    ):
        raise ValueError(
            f"shortcut {text!r} requires Ctrl or Alt (or use a function key / "
            "pass allow_unmodified=True)"
        )
    return KeyChord(key=key, modifiers=modifiers)


@dataclass
class _Binding:
    chord: KeyChord
    target: Any
    allow_repeat: bool
    allow_unmodified: bool


class ShortcutRouter:
    """Thread-safe chord-to-action registry with LIFO override semantics."""

    def __init__(
        self,
        *,
        on_change: Callable[[], None] | None = None,
        on_first_binding: Callable[[], None] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._bindings: list[_Binding] = []
        self._on_change = on_change
        self._on_first_binding = on_first_binding

    def _notify(self, *, first: bool) -> None:
        if first and self._on_first_binding is not None:
            self._on_first_binding()
        if self._on_change is not None:
            self._on_change()

    def bind(
        self,
        action_or_shortcut: Any,
        shortcut: str | None = None,
        *,
        allow_repeat: bool = False,
        allow_unmodified: bool = False,
    ) -> Callable[[], None]:
        target = action_or_shortcut
        if hasattr(target, "trigger"):
            text = shortcut if shortcut is not None else getattr(target, "shortcut", None)
            if not text:
                raise ValueError("action has no shortcut to bind")
        elif callable(target):
            text = shortcut
            if not text:
                raise ValueError("binding a callable requires an explicit shortcut")
        else:
            raise TypeError("shortcut binding target must be an Action or callable")

        chord = parse_shortcut(str(text), allow_unmodified=allow_unmodified)
        record = _Binding(chord, target, bool(allow_repeat), bool(allow_unmodified))
        with self._lock:
            first = not self._bindings
            self._bindings.append(record)
        self._notify(first=first)

        def unsubscribe() -> None:
            removed = False
            with self._lock:
                for index, item in enumerate(self._bindings):
                    if item is record:
                        del self._bindings[index]
                        removed = True
                        break
            if removed:
                self._notify(first=False)

        return unsubscribe

    def unbind(self, target: Any) -> int:
        with self._lock:
            if isinstance(target, KeyChord):
                keep = [b for b in self._bindings if b.chord != target]
            elif isinstance(target, str):
                chord = parse_shortcut(target, allow_unmodified=True)
                keep = [b for b in self._bindings if b.chord != chord]
            else:
                keep = [b for b in self._bindings if b.target is not target]
            removed = len(self._bindings) - len(keep)
            self._bindings = keep
        if removed:
            self._notify(first=False)
        return removed

    def clear(self) -> None:
        with self._lock:
            had = bool(self._bindings)
            self._bindings.clear()
        if had:
            self._notify(first=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._bindings)

    @property
    def has_bindings(self) -> bool:
        return len(self) > 0

    @staticmethod
    def _is_enabled(target: Any) -> bool:
        signal = getattr(target, "enabled_signal", None)
        if signal is not None:
            return bool(getattr(signal, "value", True))
        enabled = getattr(target, "enabled", None)
        if isinstance(enabled, bool):
            return enabled
        return True

    def handle_key(self, event: KeyEvent) -> bool:
        if event is None or not hasattr(event, "key") or event.key is None:
            return False
        try:
            key = int(event.key)
        except (TypeError, ValueError):
            return False
        modifiers = int(getattr(event, "modifiers", 0) or 0) & _MODIFIER_BITS
        repeat = bool(getattr(event, "repeat", False))

        with self._lock:
            bindings = list(self._bindings)

        # Exact VK match first: F1-F11 codes (112-122) overlap lowercase ASCII
        # letters (97-122), so lowercase-to-uppercase is only a fallback pass.
        candidate_keys = [key]
        if 97 <= key <= 122:
            candidate_keys.append(key - 32)
        for candidate in candidate_keys:
            for binding in reversed(bindings):
                chord = binding.chord
                if chord.key != candidate or chord.modifiers != modifiers:
                    continue
                if repeat and not binding.allow_repeat:
                    continue
                target = binding.target
                if not self._is_enabled(target):
                    continue
                try:
                    trigger = getattr(target, "trigger", None)
                    result = trigger() if callable(trigger) else target()
                except Exception:  # noqa: BLE001 — consume broken shortcut without leaking key
                    logger.exception("shortcut handler failed for key %s", candidate)
                    return True
                if schedule_awaitable(result):
                    return True
                if result is False:
                    continue
                return True
        return False


__all__ = ["KeyChord", "ShortcutRouter", "parse_shortcut"]
