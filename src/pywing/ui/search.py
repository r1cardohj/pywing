"""Compact rounded NSSearchField-style search input with icon and clear button."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Icon, Row, TextInput
from pywing.ui.signal import Signal
from pywing.ui.theme import themed


class SearchField(Row):
    """Rounded search field with magnifier icon and an inline clear button."""

    def __init__(
        self,
        value: Signal[str] | str = "",
        *,
        placeholder: str = "搜索",
        on_change: Callable[[str], Any] | None = None,
        on_submit: Callable[[], Any] | None = None,
        height: float = 28.0,
        font_size: float = 13.0,
        radius: float | None = None,
        background: Any = None,
        border_color: Any = None,
        icon_color: Any = None,
        text_color: Any = None,
        clearable: bool = True,
        width: Any = "fill",
        enabled: Any = True,
    ) -> None:
        value_signal = value if isinstance(value, Signal) else Signal(str(value))
        self.value_signal = value_signal
        self._on_change = on_change

        bg = background if background is not None else themed("#ffffffd9", "#1c1c1e99")
        border = border_color if border_color is not None else themed("#0000001f", "#ffffff26")
        icon_tint = icon_color if icon_color is not None else themed("#6e6e73", "#9a9aa2")
        label_color = text_color if text_color is not None else themed("#1d1d1f", "#f5f5f7")

        input_height = max(18.0, height - 2.0)
        self.input = TextInput(
            value_signal,
            on_change=on_change,
            on_submit=on_submit,
            placeholder=placeholder,
            font_size=font_size,
            color=label_color,
            background="#00000000",
            border_color="#00000000",
            border_width=0.0,
            height=input_height,
            width="fill",
            flex_grow=1,
            enabled=enabled,
        )

        def clear() -> bool:
            if str(value_signal.value or ""):
                value_signal.set("")
                if self._on_change is not None:
                    self._on_change("")
            return True

        self.clear_button = Row(
            Icon("close", size=9.0, color=icon_tint, flex_shrink=0),
            width=16.0,
            height=16.0,
            radius=8.0,
            align="center",
            justify="center",
            background=themed("#00000012", "#ffffff24"),
            cursor="pointer",
            visible=value_signal.map(lambda t: bool(str(t))) if clearable else False,
            on_click=clear,
            flex_shrink=0,
        )

        super().__init__(
            Icon("search", size=13.0, color=icon_tint, flex_shrink=0),
            self.input,
            self.clear_button,
            height=height,
            width=width,
            padding=(8, 0),
            gap=6.0,
            align="center",
            radius=float(radius) if radius is not None else max(6.0, height * 0.32),
            background=bg,
            border_color=border,
            border_width=1.0,
            enabled=enabled,
        )
        self._property(p.PROP_ROLE, "searchfield")
