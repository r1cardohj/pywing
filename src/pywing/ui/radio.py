"""Radio and RadioGroup composite controls built on core native elements."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Row, Text
from pywing.ui.events import KeyEvent
from pywing.ui.signal import Signal

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_KEY_SPACE = 32


def _normalize_option(item: Any) -> tuple[Any, str, bool]:
    if isinstance(item, dict):
        if "value" not in item:
            raise ValueError("radio option dict requires a 'value' key")
        value = item["value"]
        label = str(item.get("label", value))
        item_enabled = bool(item.get("enabled", True))
        return value, label, item_enabled
    if isinstance(item, (tuple, list)):
        if len(item) not in (2, 3):
            raise ValueError("radio option tuple must be (value, label[, enabled])")
        value, label = item[0], str(item[1])
        item_enabled = bool(item[2]) if len(item) == 3 else True
        return value, label, item_enabled
    return item, str(item), True


def RadioGroup(
    value: Signal[Any] | Any,
    options: Iterable[Any],
    *,
    on_change: Callable[[Any], Any] | None = None,
    orientation: str = "vertical",
    color: str = "#007aff",
    text_color: str = "#1d1d1f",
    font_size: float = 14.0,
    gap: float = 10.0,
    item_gap: float = 8.0,
    margin: Any = 0,
    enabled: bool | Signal[bool] = True,
    width: Any = None,
    error: str | Signal[str] = "",
    clear_error_on_change: bool = True,
    transition: float | None = None,
) -> Column:
    """A mutually exclusive radio option group with keyboard navigation.

    Each option may be a value, a ``(value, label)`` tuple, or a dict with
    ``value``/``label`` (and optional ``enabled``) keys. Returns a Column whose
    options container has ``role='radiogroup'`` and option rows have
    ``role='radio'`` and bound ``checked``.
    """
    if orientation not in ("vertical", "horizontal"):
        raise ValueError("RadioGroup orientation must be 'vertical' or 'horizontal'")
    specs = [_normalize_option(item) for item in options]
    value_signal = value if isinstance(value, Signal) else Signal(value)
    error_signal = error if isinstance(error, Signal) else Signal(str(error))
    enabled_signal = enabled if isinstance(enabled, Signal) else Signal(bool(enabled))

    def select(opt_value: Any, *, item_enabled: bool = True) -> bool:
        if not bool(enabled_signal.value) or not item_enabled:
            return False
        changed = value_signal.value != opt_value
        value_signal.set(opt_value)
        if clear_error_on_change and str(error_signal.value).strip():
            error_signal.set("")
        if changed and on_change is not None:
            on_change(opt_value)
        return True

    def move_selection(delta: int) -> bool:
        if not bool(enabled_signal.value) or not specs:
            return False
        enabled_indices = [i for i, spec in enumerate(specs) if spec[2]]
        if not enabled_indices:
            return False
        current_value = value_signal.value
        current_index = next(
            (i for i in enabled_indices if specs[i][0] == current_value), None
        )
        if current_index is None:
            next_pos = 0 if delta > 0 else len(enabled_indices) - 1
        else:
            next_pos = (enabled_indices.index(current_index) + delta) % len(enabled_indices)
        next_index = enabled_indices[next_pos]
        return select(specs[next_index][0], item_enabled=specs[next_index][2])

    item_rows: list[Row] = []
    for opt_value, label, item_enabled in specs:
        checked_binding = value_signal.map(lambda v, opt=opt_value: v == opt)
        is_enabled = enabled_signal.map(
            lambda on, ie=item_enabled: bool(on) and ie
        )
        outer_ring = Column(
            Column(
                width=8.0,
                height=8.0,
                radius=4.0,
                background=color,
                visible=checked_binding,
            ),
            width=16.0,
            height=16.0,
            radius=8.0,
            align="center",
            justify="center",
            border_width=1.5,
            border_color=checked_binding.map(lambda c: color if c else "#767676"),
            flex_shrink=0,
            transition=transition,
        )
        label_text = Text(
            label,
            font_size=font_size,
            line_height=font_size * 1.4,
            color=text_color,
            wrap=True,
        )
        row = Row(
            outer_ring,
            label_text,
            gap=item_gap,
            align="center",
            cursor="pointer",
            focusable=is_enabled,
            role="radio",
            checked=checked_binding,
            enabled=is_enabled,
            width="fill" if orientation == "vertical" else None,
            on_click=lambda opt=opt_value, ie=item_enabled: select(opt, item_enabled=ie),
            on_key=_make_item_key_handler(
                opt_value, item_enabled, select, move_selection
            ),
        )
        row._property(p.PROP_TEXT, label)
        row._property(p.PROP_FOCUS_OUTLINE_OFFSET, 2.0)
        row.checked_signal = value_signal  # type: ignore[attr-defined]
        item_rows.append(row)

    items_container: Element
    if orientation == "horizontal":
        items_container = Row(*item_rows, gap=gap, width=width)
    else:
        items_container = Column(*item_rows, gap=gap, width=width)
    items_container._property(p.PROP_ROLE, "radiogroup")

    error_text = Text(
        error_signal,
        font_size=12.0,
        color="#dc2626",
        wrap=True,
        visible=error_signal.map(lambda msg: bool(str(msg).strip())),
        width=width or "fill",
    )
    group = Column(
        items_container,
        error_text,
        gap=6.0,
        margin=margin,
        width=width or "fill",
    )
    group.value_signal = value_signal  # type: ignore[attr-defined]
    group.error_signal = error_signal  # type: ignore[attr-defined]
    group.item_rows = item_rows  # type: ignore[attr-defined]
    group.select_value = select  # type: ignore[attr-defined]
    group.move_selection = move_selection  # type: ignore[attr-defined]
    return group


def _make_item_key_handler(
    opt_value: Any,
    item_enabled: bool,
    select: Callable[..., bool],
    move_selection: Callable[[int], bool],
) -> Callable[[KeyEvent], bool]:
    def handle_key(event: KeyEvent) -> bool:
        key = int(getattr(event, "key", 0) or 0)
        if key == _KEY_SPACE:
            return select(opt_value, item_enabled=item_enabled)
        if key in (_KEY_LEFT, _KEY_UP):
            return move_selection(-1)
        if key in (_KEY_RIGHT, _KEY_DOWN):
            return move_selection(1)
        return False

    return handle_key
