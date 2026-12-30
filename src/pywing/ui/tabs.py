"""Tab bar composite with an animated C++ transition underline indicator."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Row, Text
from pywing.ui.signal import Signal, combine
from pywing.ui.theme import themed

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_KEY_HOME = 36
_KEY_END = 35


def _tab_spec(item: Any) -> tuple[Any, str, bool]:
    if isinstance(item, dict):
        if "value" not in item:
            raise ValueError("tab dict requires a 'value' key")
        value = item["value"]
        label = str(item.get("label", value))
        item_enabled = bool(item.get("enabled", True))
        return value, label, item_enabled
    if isinstance(item, (tuple, list)):
        if len(item) in (2, 3):
            value, label = item[0], str(item[1])
            item_enabled = bool(item[2]) if len(item) == 3 else True
            return value, label, item_enabled
        raise ValueError("tab tuple must be (value, label[, enabled])")
    return item, str(item), True


def Tabs(
    value: Signal[Any] | Any = None,
    items: Iterable[Any] = (),
    *,
    on_change: Callable[[Any], Any] | None = None,
    tab_width: float = 128.0,
    height: float = 40.0,
    font_size: float = 14.0,
    accent: str = "#007aff",
    text_color: str | None = None,
    indicator_height: float = 2.5,
    indicator_inset: float = 12.0,
    gap: float = 0.0,
    enabled: Any = True,
    width: Any = None,
    transition: float | None = 180.0,
) -> Element:
    specs = [_tab_spec(item) for item in items]
    resolved_text_color = themed("#64748b", "#94a3b8") if text_color is None else text_color
    enabled_indices = [i for i, spec in enumerate(specs) if spec[2]]
    if not specs:
        raise ValueError("Tabs requires at least one item")
    initial = (
        value
        if isinstance(value, Signal)
        else Signal(specs[0][0] if value is None else value)
    )
    value_signal = initial

    indicator_width = max(4.0, tab_width - 2.0 * indicator_inset)
    pitch = tab_width + gap

    def index_for(v: Any) -> int:
        for i, (k, _l, ie) in enumerate(specs):
            if ie and k == v:
                return i
        return enabled_indices[0] if enabled_indices else 0

    def select_index(idx: int) -> bool:
        if not (0 <= idx < len(specs)):
            return False
        k, _label, item_enabled = specs[idx]
        if not item_enabled:
            return False
        changed = value_signal.value != k
        value_signal.set(k)
        if changed and on_change is not None:
            on_change(k)
        return True

    def move_selection(delta: int) -> bool:
        if not enabled_indices:
            return False
        cur = value_signal.value
        pos = index_for(cur)
        cur_pos = enabled_indices.index(pos) if pos in enabled_indices else 0
        next_pos = (cur_pos + delta) % len(enabled_indices)
        return select_index(enabled_indices[next_pos])

    def handle_key(event: Any) -> bool:
        key = int(getattr(event, "key", 0) or 0)
        if key in (_KEY_RIGHT, _KEY_DOWN):
            return move_selection(1)
        if key in (_KEY_LEFT, _KEY_UP):
            return move_selection(-1)
        if key == _KEY_HOME:
            return select_index(enabled_indices[0]) if enabled_indices else False
        if key == _KEY_END:
            return select_index(enabled_indices[-1]) if enabled_indices else False
        return False

    tab_rows: list[Element] = []
    for idx, (k, label, item_enabled) in enumerate(specs):
        selected_binding = value_signal.map(lambda v, vk=k: v == vk)
        item_row = Row(
            Text(
                label,
                font_size=font_size,
                font_weight=500,
                color=combine(
                    value_signal,
                    resolved_text_color,
                    lambda v, tc, vk=k: accent if v == vk else tc,
                ),
                wrap=False,
                ellipsis=True,
                transition=transition,
            ),
            width=tab_width,
            height=height,
            align="center",
            justify="center",
            flex_shrink=0,
            cursor="pointer" if item_enabled else "default",
            focusable=True,
            role="tab",
            selected=selected_binding,
            enabled=item_enabled,
            on_click=lambda i=idx: select_index(i),
            on_key=handle_key,
        )
        item_row._property(p.PROP_TEXT, label)
        tab_rows.append(item_row)

    header = Row(
        *tab_rows,
        gap=gap,
        align="center",
        width=len(specs) * tab_width + max(0, len(specs) - 1) * gap,
        height=height,
        flex_shrink=0,
        role="tablist",
    )
    strip_width = len(specs) * tab_width + max(0, len(specs) - 1) * gap
    spacer = Column(
        width=value_signal.map(lambda v: index_for(v) * pitch + indicator_inset),
        height=indicator_height,
        flex_shrink=0,
        transition=transition,
    )
    indicator = Column(
        width=indicator_width,
        height=indicator_height,
        radius=indicator_height * 0.5,
        background=accent,
        flex_shrink=0,
    )
    strip = Row(
        spacer,
        indicator,
        gap=0,
        align="center",
        justify="start",
        width=strip_width,
        height=indicator_height,
        flex_shrink=0,
    )

    container = Column(
        header,
        strip,
        gap=0,
        width=width,
        align="start",
        enabled=enabled,
    )
    container.value_signal = value_signal
    container.tabs_header = header
    container.tab_rows = tab_rows
    container.tabs_indicator = indicator
    container.tabs_indicator_spacer = spacer
    container.handle_key = handle_key
    container.select_index = select_index
    return container
