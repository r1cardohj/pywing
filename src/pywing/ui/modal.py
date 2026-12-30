"""Modal dialog overlay composite."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Icon, Row, Text
from pywing.ui.events import KeyEvent
from pywing.ui.signal import Signal

_KEY_ESC = 27


class Modal(Column):
    """Full-screen overlay dialog using the engine focus scope and scrim.

    Include the Modal element in the root view's tree and control it with a
    ``Signal[bool]`` or ``modal.open()`` / ``modal.close()``.
    """

    def __init__(
        self,
        visible: Signal[bool] | bool = False,
        *children: Element,
        title: str = "",
        on_close: Callable[[], Any] | None = None,
        close_on_esc: bool = True,
        close_on_backdrop: bool = True,
        width: float = 460.0,
        scrim_color: str = "#0f172a66",
        background: str = "#ffffff",
        text_color: str = "#0f172a",
        radius: float = 12.0,
        z_index: int = 200,
        transition: float | None = 120.0,
    ) -> None:
        self.visible_signal = visible if isinstance(visible, Signal) else Signal(bool(visible))
        self._on_close = on_close
        self._close_on_esc = bool(close_on_esc)
        self._close_on_backdrop = bool(close_on_backdrop)

        card_children: list[Element] = []
        if title:
            close_btn = Row(
                Icon("close", size=14, color="#64748b"),
                width=28,
                height=28,
                align="center",
                justify="center",
                radius=6,
                cursor="pointer",
                on_click=self.close,
            )
            card_children.append(
                Row(
                    Text(title, font_size=18, font_weight=700, color=text_color, wrap=True, flex_grow=1),
                    close_btn,
                    gap=12,
                    align="center",
                    width="fill",
                )
            )
        card_children.extend(children)

        self.card = Column(
            *card_children,
            width=width,
            padding=22,
            gap=14,
            background=background,
            border_color="#e2e8f0",
            border_width=1,
            radius=radius,
            shadow=True,
            on_click=lambda: True,
            transition=transition,
        )
        self.card._property(p.PROP_ROLE, "dialog")

        super().__init__(
            self.card,
            visible=self.visible_signal,
            overlay=True,
            focus_scope=True,
            z_index=z_index,
            x=0.0,
            y=0.0,
            width="fill",
            height="fill",
            background=scrim_color,
            align="center",
            justify="center",
            on_click=self._on_scrim_click,
            on_key=self._on_modal_key,
        )

    def open(self) -> None:
        self.visible_signal.set(True)

    def close(self) -> None:
        was_open = bool(self.visible_signal.value)
        if was_open:
            self.visible_signal.set(False)
        if was_open and self._on_close is not None:
            self._on_close()

    def _on_scrim_click(self) -> bool:
        if self._close_on_backdrop:
            self.close()
        return True

    def _on_modal_key(self, event: KeyEvent) -> bool:
        if self._close_on_esc and event.key == _KEY_ESC:
            self.close()
            return True
        return False
