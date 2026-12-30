from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Icon, Row, Text
from pywing.ui.signal import Signal
from pywing.ui.theme import themed


def Checkbox(
    checked: Signal[bool] | bool,
    *,
    label: str | Signal[str] = "",
    on_change: Callable[[bool], Any] | None = None,
    color: str = "#007aff",
    text_color: str | None = None,
    font_size: float = 13.0,
    gap: float = 8.0,
    margin: Any = 0,
    enabled: Any = True,
    width: Any = None,
) -> Element:
    checked_signal = checked if isinstance(checked, Signal) else Signal(bool(checked))

    box = Column(
        Icon("check", size=10.0, color="#ffffff", visible=checked_signal),
        width=14.0,
        height=14.0,
        align="center",
        justify="center",
        radius=3.0,
        border_width=1.0,
        border_color=checked_signal.map(
            lambda value: p.color(color if value else "#767676")
        ),
        background=checked_signal.map(
            lambda value: p.color(color if value else "#00000000")
        ),
        flex_shrink=0,
    )
    label_text = Text(
        label,
        font_size=font_size,
        line_height=font_size * 1.45,
        color=themed("#1d1d1f", "#f5f5f7") if text_color is None else text_color,
        wrap=False,
    )

    def toggle() -> None:
        next_value = not bool(checked_signal.value)
        checked_signal.set(next_value)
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
        if key_code == 32:
            toggle()
            return True
        return False

    row = Row(
        box,
        label_text,
        gap=gap,
        align="center",
        margin=margin,
        width=width,
        radius=4.0,
        cursor="pointer",
        focusable=True,
        role="checkbox",
        checked=checked_signal,
        on_click=handle_click,
        on_key=handle_key,
        enabled=enabled,
    )
    row._property(p.PROP_FOCUS_OUTLINE_OFFSET, 2.0)
    row.checked_signal = checked_signal
    row.checkbox_box = box
    row.checkbox_label = label_text
    return row
