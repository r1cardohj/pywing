"""Native macOS-style slider backed by engine-level pointer dragging."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import (
    Element,
    _color_value,
    _cursor_value,
    _length_value,
    _set_common_props,
    _set_item_constraints,
)
from pywing.ui.signal import Binding, Signal
from pywing.ui.theme import themed

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_KEY_HOME = 36
_KEY_END = 35


class Slider(Element):
    """Native continuous/stepped slider with white thumb and accent fill.

    Dragging is handled natively in C++ for smooth tracking; keyboard arrows,
    Home and End update ``value_signal`` and fire ``on_change`` with floats.
    """

    kind = p.NodeKind.SLIDER

    def __init__(
        self,
        value: float | Signal[float] | Binding[float] = 0.0,
        *,
        min: float = 0.0,
        max: float = 1.0,
        step: float | None = None,
        on_change: Callable[[float], Any] | None = None,
        fill_color: Any = None,
        track_color: Any = None,
        width: float | str | p.Length | None = "fill",
        height: float = 24.0,
        enabled: Any = True,
        visible: Any = True,
        margin: Any = 0,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        flex_basis: Any = None,
        align_self: str = "auto",
        transition: float | None = None,
    ) -> None:
        super().__init__()
        self.children: tuple[Element, ...] = ()
        if max <= min:
            raise ValueError("Slider requires max > min")

        if isinstance(value, Signal):
            value_signal = value
        elif isinstance(value, Binding):
            value_signal = Signal(float(value.value))
        else:
            value_signal = Signal(float(value))
        self.value_signal = value_signal
        self._on_change = on_change
        self.min_value = float(min)
        self.max_value = float(max)
        self.step = float(step) if step is not None and float(step) > 0 else None

        self._property(p.PROP_SLIDER_VALUE, value_signal.map(float))
        self._property(p.PROP_SLIDER_MIN, self.min_value)
        self._property(p.PROP_SLIDER_MAX, self.max_value)
        if self.step is not None:
            self._property(p.PROP_SLIDER_STEP, self.step)
        self._property(p.PROP_NUMERIC_VALUE, value_signal.map(float))
        self._property(
            p.PROP_PROGRESS_TRACK,
            _color_value(track_color if track_color is not None else themed("#dfdfdf", "#3a3a3e")),
        )
        self._property(
            p.PROP_PROGRESS_FILL,
            _color_value(fill_color if fill_color is not None else themed("#007aff", "#0a84ff")),
        )
        _set_common_props(self, enabled, visible, transition=transition)
        self._property(p.PROP_WIDTH, _length_value(width))
        self._property(p.PROP_HEIGHT, _length_value(height))
        self._property(p.PROP_RADIUS, 3.0)

        def apply_value(raw: float) -> bool:
            clamped = float(raw)
            if clamped < self.min_value:
                clamped = self.min_value
            elif clamped > self.max_value:
                clamped = self.max_value
            if self.step is not None:
                clamped = self.min_value + round((clamped - self.min_value) / self.step) * self.step
                clamped = round(clamped, 6)
                if clamped < self.min_value:
                    clamped = self.min_value
                elif clamped > self.max_value:
                    clamped = self.max_value
            changed = abs(value_signal.value - clamped) > 1e-9
            value_signal.set(clamped)
            if changed and self._on_change is not None:
                self._on_change(clamped)
            return True

        self.set_value = apply_value

        def handle_key(event: Any) -> bool:
            key = getattr(event, "key", event if isinstance(event, int) else 0)
            try:
                key_code = int(key)
            except (TypeError, ValueError):
                return False
            cur = float(value_signal.value)
            increment = self.step if self.step is not None else (self.max_value - self.min_value) / 20.0
            if key_code in (_KEY_LEFT, _KEY_UP):
                return apply_value(cur - increment)
            if key_code in (_KEY_RIGHT, _KEY_DOWN):
                return apply_value(cur + increment)
            if key_code == _KEY_HOME:
                return apply_value(self.min_value)
            if key_code == _KEY_END:
                return apply_value(self.max_value)
            return False

        def handle_engine_change(v: Any) -> bool:
            fval = float(v)
            value_signal.set(fval)
            if self._on_change is not None:
                self._on_change(fval)
            return True

        self.handlers["change"] = handle_engine_change
        self.handlers["key"] = handle_key

        _set_item_constraints(
            self,
            margin=margin,
            min_width=None,
            min_height=None,
            max_width=None,
            max_height=None,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            flex_basis=flex_basis,
            align_self=align_self,
        )
        self._property(p.PROP_FOCUSABLE, True)
        self._property(p.PROP_ROLE, "slider")
        self._property(p.PROP_CURSOR, _cursor_value("pointer"))

