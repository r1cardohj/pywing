"""macOS segmented control with capsule track and keyboard navigation."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Row, Text
from pywing.ui.signal import Binding, Signal, as_binding, combine
from pywing.ui.theme import themed

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_KEY_HOME = 36
_KEY_END = 35


def _segment_spec(item: Any) -> tuple[Any, str, bool]:
    if isinstance(item, dict):
        if "value" not in item:
            raise ValueError("segment dict requires a 'value' key")
        value = item["value"]
        label = str(item.get("label", value))
        enabled = bool(item.get("enabled", True))
        return value, label, enabled
    if isinstance(item, (tuple, list)):
        if len(item) in (2, 3):
            value, label = item[0], str(item[1])
            enabled = bool(item[2]) if len(item) == 3 else True
            return value, label, enabled
        raise ValueError("segment tuple must be (value, label[, enabled])")
    return item, str(item), True


def _source(value: Any) -> Binding:
    return as_binding(value) or as_binding(Signal(value))


class SegmentedControl(Row):
    """macOS ``NSSegmentedControl``-style control.

    With ``accent=None`` (default) selected segments use a raised light capsule on a
    subtle gray track; pass ``accent`` for an accent-colored selected capsule.
    """

    def __init__(
        self,
        value: Signal[Any] | Any = None,
        items: Iterable[Any] = (),
        *,
        on_change: Callable[[Any], Any] | None = None,
        accent: str | None = None,
        height: float = 28.0,
        font_size: float = 13.0,
        track_color: Any = None,
        selected_color: Any = None,
        text_color: Any = None,
        selected_text_color: Any = None,
        equal_widths: bool = True,
        gap: float = 2.0,
        padding: float = 2.0,
        radius: float | None = None,
        transition: float | None = 140.0,
        width: float | None = None,
        enabled: Any = True,
    ) -> None:
        self._specs = [_segment_spec(item) for item in items]
        if not self._specs:
            raise ValueError("SegmentedControl requires at least one item")
        enabled_indices = [i for i, spec in enumerate(self._specs) if spec[2]]
        initial = (
            value
            if isinstance(value, Signal)
            else Signal(self._specs[0][0] if value is None else value)
        )
        self.value_signal = initial
        self._on_change = on_change

        track_bg = (
            track_color
            if track_color is not None
            else themed("#00000012", "#ffffff1c")
        )
        if accent is not None:
            selected_bg: Any = accent
            default_selected_text: Any = "#ffffff"
        else:
            selected_bg = (
                selected_color
                if selected_color is not None
                else themed("#ffffff", "#5e5e64")
            )
            default_selected_text = themed("#1d1d1f", "#ffffff")
        unselected_text = text_color if text_color is not None else themed("#1d1d1f", "#d1d1d6")
        selected_text = selected_text_color if selected_text_color is not None else default_selected_text

        count = len(self._specs)
        if width is not None:
            seg_width: float | None = max(
                8.0, (float(width) - 2.0 * padding - (count - 1) * gap) / count
            )
            total_width: Any = float(width)
        elif equal_widths:
            est = max(
                sum(font_size * (0.95 if ord(ch) > 127 else 0.56) for ch in spec[1])
                for spec in self._specs
            )
            seg_width = max(40.0, est + 24.0)
            total_width = count * seg_width + (count - 1) * gap + 2.0 * padding
        else:
            seg_width = None
            total_width = None

        track_radius = float(radius) if radius is not None else (height - 2 * padding) * 0.5
        seg_radius = max(2.0, track_radius - padding * 0.75)

        self._enabled_indices = enabled_indices

        def index_for(v: Any) -> int:
            for i, (k, _l, ie) in enumerate(self._specs):
                if ie and k == v:
                    return i
            return enabled_indices[0] if enabled_indices else 0

        def select_index(i: int) -> bool:
            if not (0 <= i < count):
                return False
            k, _label, item_enabled = self._specs[i]
            if not item_enabled:
                return False
            changed = self.value_signal.value != k
            self.value_signal.set(k)
            if changed and self._on_change is not None:
                self._on_change(k)
            return True

        def move_selection(delta: int) -> bool:
            if not self._enabled_indices:
                return False
            cur = index_for(self.value_signal.value)
            pos = (
                self._enabled_indices.index(cur)
                if cur in self._enabled_indices
                else 0
            )
            next_pos = (pos + delta) % len(self._enabled_indices)
            return select_index(self._enabled_indices[next_pos])

        def handle_key(event: Any) -> bool:
            key = int(getattr(event, "key", event if isinstance(event, int) else 0) or 0)
            if key in (_KEY_RIGHT, _KEY_DOWN):
                return move_selection(1)
            if key in (_KEY_LEFT, _KEY_UP):
                return move_selection(-1)
            if key == _KEY_HOME:
                return select_index(self._enabled_indices[0]) if self._enabled_indices else False
            if key == _KEY_END:
                return select_index(self._enabled_indices[-1]) if self._enabled_indices else False
            return False

        self.select_index = select_index
        self.handle_key = handle_key

        selected_src = _source(selected_bg)
        self.segments: list[Row] = []
        for idx, (k, label, item_enabled) in enumerate(self._specs):
            sel_binding = self.value_signal.map(lambda v, vk=k: v == vk)
            bg_binding = combine(
                self.value_signal,
                selected_src,
                lambda v, sb, vk=k: sb if v == vk else "#00000000",
            )
            hover_binding = combine(
                self.value_signal,
                selected_src,
                lambda v, sb, vk=k: sb if v == vk else "#ffffff4d",
            )
            text_color_binding = _text_color_binding(
                self.value_signal, k, selected_text, unselected_text
            )
            segment = Row(
                Text(
                    label,
                    font_size=font_size,
                    font_weight=500,
                    color=text_color_binding,
                    wrap=False,
                    ellipsis=True,
                    transition=transition,
                ),
                width=seg_width if seg_width is not None else "fill",
                height=height - 2.0 * padding,
                padding=(0, 10),
                align="center",
                justify="center",
                radius=seg_radius,
                background=bg_binding,
                hover_background=hover_binding,
                flex_grow=0 if seg_width is not None else 1,
                flex_shrink=0 if equal_widths else 1,
                cursor="pointer" if item_enabled else "default",
                focusable=False,
                role="radio",
                checked=sel_binding,
                selected=sel_binding,
                enabled=item_enabled,
                on_click=lambda i=idx: select_index(i),
                transition=transition,
            )
            segment._property(p.PROP_TEXT, label)
            self.segments.append(segment)

        super().__init__(
            *self.segments,
            width=total_width if total_width is not None else "fill",
            height=height,
            padding=padding,
            gap=gap,
            align="center",
            justify="center",
            background=track_bg,
            radius=float(radius) if radius is not None else height * 0.5,
            focusable=True,
            role="radiogroup",
            on_key=handle_key,
            enabled=enabled,
        )
        self._property(p.PROP_FOCUS_OUTLINE_OFFSET, 2.0)
        self._index_for = index_for


def _text_color_binding(
    value_signal: Signal[Any],
    key: Any,
    selected_text: Any,
    unselected_text: Any,
) -> Binding[str]:
    sel_src = _source(selected_text)
    un_src = _source(unselected_text)
    return combine(
        value_signal,
        combine(sel_src, un_src, lambda s, u: (s, u)),
        lambda v, pair, vk=key: pair[0] if v == vk else pair[1],
    )
