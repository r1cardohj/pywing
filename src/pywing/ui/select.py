"""Anchored dropdown Select styled after macOS NSPopUpButton and NSMenu."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Icon, Row, Text
from pywing.ui.events import KeyEvent
from pywing.ui.signal import Signal, combine
from pywing.ui.theme import themed

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_KEY_HOME = 36
_KEY_END = 35
_KEY_SPACE = 32
_KEY_ENTER = 13
_KEY_ESC = 27


def _option_spec(item: Any) -> tuple[Any, str, bool]:
    if isinstance(item, dict):
        if "value" not in item:
            raise ValueError("select option dict requires a 'value' key")
        value = item["value"]
        label = str(item.get("label", value))
        item_enabled = bool(item.get("enabled", True))
        return value, label, item_enabled
    if isinstance(item, (tuple, list)):
        if len(item) in (2, 3):
            value, label = item[0], str(item[1])
            item_enabled = bool(item[2]) if len(item) == 3 else True
            return value, label, item_enabled
        raise ValueError("select option tuple must be (value, label[, enabled])")
    return item, str(item), True


class Select(Column):
    """macOS-style popup button + rounded menu dropdown.

    Closed: soft neutral fill, subtle border and double-chevron glyph. Open:
    accent-blue button with white label and elevated rounded menu with check
    gutter and blue rounded selection highlight.
    """

    def __init__(
        self,
        options: Iterable[Any],
        value: Signal[Any] | Any = None,
        *,
        placeholder: str = "请选择",
        on_change: Callable[[Any], Any] | None = None,
        width: float | str | None = None,
        popup_width: float | None = None,
        height: float = 28.0,
        font_size: float = 13.0,
        accent: str = "#007aff",
        text_color: str | None = None,
        button_color: str | None = None,
        popup_color: str | None = None,
        enabled: bool | Signal[bool] = True,
        z_index: int = 500,
    ) -> None:
        self._specs = [_option_spec(item) for item in options]
        self.value_signal = value if isinstance(value, Signal) else Signal(value)
        self.enabled_signal = enabled if isinstance(enabled, Signal) else Signal(bool(enabled))
        self.open_signal = Signal(False)
        self.highlight = Signal(0)
        label_text_color = themed("#1d1d1f", "#f5f5f7") if text_color is None else text_color
        trigger_bg = themed("#00000000", "#00000000") if button_color is None else button_color
        trigger_border = themed("#00000000", "#00000000") if button_color is None else themed("#d4d4d8", "#3a3a40")
        chevron_bg = combine(
            self.open_signal,
            themed("#00000012", "#ffffff24"),
            lambda opened, cb: "#00000000" if opened else cb,
        )
        menu_bg = themed("#f7f7f7", "#1e1e20") if popup_color is None else popup_color
        option_text_color = themed("#1d1d1f", "#f5f5f7") if text_color is None else text_color
        self._on_change = on_change
        self._placeholder = placeholder

        label_text = Text(
            self.value_signal.map(self._label_for),
            font_size=font_size,
            font_weight=500,
            color=label_text_color,
            wrap=False,
            ellipsis=True,
            flex_grow=1,
            transition=100,
        )

        chevron_color = themed("#6e6e73", "#9a9aa2")
        double_chevron = Column(
            Icon("chevron-up", size=8.5, color=chevron_color, flex_shrink=0),
            Icon("chevron-down", size=8.5, color=chevron_color, flex_shrink=0),
            width=12.0,
            height=17.0,
            align="center",
            justify="center",
            gap=0.0,
            flex_shrink=0,
        )

        chevron_box = Row(
            double_chevron,
            width=20.0,
            height=18.0,
            radius=5.0,
            background=chevron_bg,
            align="center",
            justify="center",
            flex_shrink=0,
        )
        self.trigger = Row(
            label_text,
            chevron_box,
            gap=6,
            align="center",
            justify="space-between",
            width=width,
            height=height,
            padding=(8, 0),
            background=trigger_bg,
            border_color=trigger_border,
            border_width=1.0,
            radius=7.0,
            cursor="pointer",
            focusable=True,
            role="combobox",
            expanded=self.open_signal,
            enabled=enabled,
            on_click=self.toggle,
            on_key=self._on_trigger_key,
            transition=110,
        )
        self.trigger._property(p.PROP_TEXT, self.value_signal.map(self._label_for))
        self.trigger_label = label_text

        option_rows: list[Row] = []
        for idx, (opt_value, opt_label, item_enabled) in enumerate(self._specs):
            selected_binding = self.value_signal.map(lambda v, ov=opt_value: v == ov)
            active_binding = self.highlight.map(lambda h, row_idx=idx: h == row_idx)
            check_color = accent
            check_slot = Column(
                Icon(
                    "check",
                    size=11.0,
                    color=check_color,
                    hover_color="#ffffff",
                    visible=selected_binding,
                    flex_shrink=0,
                ),
                width=12.0,
                height=16.0,
                align="center",
                justify="center",
                flex_shrink=0,
            )

            option_row = Row(
                check_slot,
                Text(
                    opt_label,
                    font_size=font_size,
                    color=option_text_color if item_enabled else "#86868b",
                    hover_color="#ffffff",
                    wrap=False,
                    ellipsis=True,
                    flex_grow=1,
                ),
                gap=5,
                align="center",
                width="fill",
                height=24.0,
                padding=(7, 0),
                radius=5.0,
                cursor="pointer" if item_enabled else "default",
                focusable=False,
                role="option",
                selected=selected_binding,
                enabled=item_enabled,
                active=active_binding,
                hover_background=accent,
                on_pointer=lambda e, i=idx, ie=item_enabled: self._on_option_pointer(i, ie, e),
                on_click=lambda v=opt_value, ie=item_enabled: self._choose(v, ie),
            )
            option_row._property(p.PROP_TEXT, opt_label)
            option_rows.append(option_row)

        max_label_w = max(
            sum(font_size * (1.0 if ord(ch) > 127 else 0.55) for ch in label)
            for _v, label, _ie in self._specs
        ) if self._specs else 120.0
        resolved_popup_width = (
            float(popup_width)
            if popup_width is not None
            else (
                float(width)
                if isinstance(width, (int, float)) and not isinstance(width, bool)
                else max(160.0, max_label_w + 46.0)
            )
        )
        self.popup = Column(
            *option_rows,
            overlay=True,
            z_index=z_index + 1,
            visible=self.open_signal,
            anchor=self.trigger,
            placement="bottom",
            placement_align="start",
            placement_offset=4.0,
            width=resolved_popup_width,
            padding=6.0,
            gap=0.0,
            background=menu_bg,
            border_color=themed("#0000001c", "#ffffff1f"),
            border_width=1,
            radius=10.0,
            shadow=True,
        )
        self.popup._property(p.PROP_ROLE, "listbox")

        self.backdrop = Column(
            overlay=True,
            z_index=z_index,
            visible=self.open_signal,
            x=0.0,
            y=0.0,
            width="fill",
            height="fill",
            background="#00000000",
            on_click=self._on_backdrop_click,
        )
        self.option_rows = option_rows

        super().__init__(
            self.trigger,
            self.backdrop,
            self.popup,
            gap=0,
            width=width,
        )



    def _label_for(self, val: Any) -> str:
        if val is not None:
            for opt_value, label, _ie in self._specs:
                if opt_value == val:
                    return label
        return self._placeholder

    def open_dropdown(self) -> bool:
        if not bool(self.enabled_signal.value):
            return False
        enabled_indices = [i for i, spec in enumerate(self._specs) if spec[2]]
        if not enabled_indices:
            return False
        current_value = self.value_signal.value
        start_idx = next(
            (i for i in enabled_indices if self._specs[i][0] == current_value),
            enabled_indices[0],
        )
        self.highlight.set(start_idx)
        self.open_signal.set(True)
        return True

    def close_dropdown(self) -> None:
        self.open_signal.set(False)

    def toggle(self) -> bool:
        if bool(self.open_signal.value):
            self.close_dropdown()
            return True
        return self.open_dropdown()

    def _on_option_pointer(self, idx: int, item_enabled: bool, event: Any) -> bool:
        if (
            item_enabled
            and getattr(event, "phase", None) in ("move", "down")
            and self.highlight.value != idx
        ):
            self.highlight.set(idx)
        return False

    def _choose(self, opt_value: Any, item_enabled: bool = True) -> bool:
        if not bool(self.enabled_signal.value) or not item_enabled:
            return False
        changed = self.value_signal.value != opt_value
        self.value_signal.set(opt_value)
        self.close_dropdown()
        if changed and self._on_change is not None:
            self._on_change(opt_value)
        return True

    def _on_backdrop_click(self) -> bool:
        self.close_dropdown()
        return True





    def _move_highlight(self, delta: int) -> bool:
        enabled_indices = [i for i, spec in enumerate(self._specs) if spec[2]]
        if not enabled_indices:
            return False
        current = self.highlight.value
        pos = enabled_indices.index(current) if current in enabled_indices else 0
        next_pos = (pos + delta) % len(enabled_indices)
        self.highlight.set(enabled_indices[next_pos])
        return True

    def _on_trigger_key(self, event: KeyEvent) -> bool:
        key = int(getattr(event, "key", 0) or 0)
        if not bool(self.open_signal.value):
            if key in (_KEY_SPACE, _KEY_ENTER, _KEY_DOWN):
                return self.open_dropdown()
            return False

        if key in (_KEY_DOWN, _KEY_RIGHT):
            return self._move_highlight(1)
        if key in (_KEY_UP, _KEY_LEFT):
            return self._move_highlight(-1)
        if key == _KEY_HOME:
            for i, spec in enumerate(self._specs):
                if spec[2]:
                    self.highlight.set(i)
                    return True
            return False
        if key == _KEY_END:
            for i in range(len(self._specs) - 1, -1, -1):
                if self._specs[i][2]:
                    self.highlight.set(i)
                    return True
            return False
        if key in (_KEY_ENTER, _KEY_SPACE):
            idx = self.highlight.value
            if 0 <= idx < len(self._specs):
                opt_value, _label, item_enabled = self._specs[idx]
                return self._choose(opt_value, item_enabled)
            self.close_dropdown()
            return True
        if key == _KEY_ESC:
            self.close_dropdown()
            return True
        return False
