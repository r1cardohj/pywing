"""iOS/macOS-style toggle Switch composite with C++ transition animation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Row, Text
from pywing.ui.signal import Signal, combine
from pywing.ui.theme import themed


def Switch(
    value: Signal[bool] | bool = False,
    *,
    label: str | Signal[str] = "",
    on_change: Callable[[bool], Any] | None = None,
    accent: str = "#007aff",
    track_color: str | None = None,
    thumb_color: str = "#ffffff",
    track_width: float = 36.0,
    track_height: float = 16.0,
    font_size: float = 13.0,
    text_color: str | None = None,
    gap: float = 10.0,
    inset: float = 1.5,
    thumb_width: float | None = None,
    margin: Any = 0,
    enabled: Any = True,
    width: Any = None,
    transition: float | None = 180.0,
) -> Element:
    value_signal = value if isinstance(value, Signal) else Signal(bool(value))
    track_bg = themed("#dcdcdc", "#3a3a3e") if track_color is None else track_color
    label_color = themed("#1d1d1f", "#f5f5f7") if text_color is None else text_color
    thumb_h = max(4.0, track_height - 2.0 * inset)
    thumb_w = float(thumb_width) if thumb_width is not None else max(thumb_h, track_height + 5.0)
    travel = max(0.0, track_width - 2.0 * inset - thumb_w)

    thumb = Column(
        width=thumb_w,
        height=thumb_h,
        radius=thumb_h * 0.5,
        background=thumb_color,
        shadow=True,
        flex_shrink=0,
    )
    spacer = Column(
        width=value_signal.map(lambda on: travel if on else 0.0),
        height=thumb_h,
        flex_shrink=0,
        transition=transition,
    )
    track = Row(
        spacer,
        thumb,
        width=track_width,
        height=track_height,
        align="center",
        justify="start",
        padding=inset,
        radius=track_height * 0.5,
        background=combine(value_signal, track_bg, lambda on, tb: p.color(accent if on else tb)),
        flex_shrink=0,
        transition=transition,
    )

    def toggle() -> None:
        next_value = not bool(value_signal.value)
        value_signal.set(next_value)
        if on_change is not None:
            on_change(next_value)

    def handle_click() -> bool:
        toggle()
        return True

    def handle_key(event: Any) -> bool:
        key = getattr(event, "key", event)
        try:
            key_code = int(key)
        except (TypeError, ValueError):
            return False
        if key_code in (32, 13):
            toggle()
            return True
        return False

    row = Row(
        track,
        Text(label, font_size=font_size, color=label_color, wrap=False)
        if label
        else Column(),
        gap=gap if label else 0.0,
        align="center",
        margin=margin,
        width=width,
        cursor="pointer",
        focusable=True,
        role="switch",
        checked=value_signal,
        on_click=handle_click,
        on_key=handle_key,
        enabled=enabled,
    )
    row._property(p.PROP_FOCUS_OUTLINE_OFFSET, 2.0)
    row.value_signal = value_signal
    row.switch_track = track
    row.switch_thumb = thumb
    return row
