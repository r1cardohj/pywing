"""Form field composites for native UI."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pywing.ui.elements import Column, Element, Row, Text, TextInput
from pywing.ui.signal import Signal


class TextField(Column):
    """Label + TextInput + validation error text composite."""

    def __init__(
        self,
        value: Signal[str] | str,
        *,
        label: str = "",
        placeholder: str = "",
        error: str | Signal[str] = "",
        on_change: Callable[[str], Any] | None = None,
        on_submit: Callable[[], Any] | None = None,
        required: bool = False,
        clear_error_on_change: bool = True,
        font_size: float = 14.0,
        height: float = 38.0,
        width: Any = "fill",
        enabled: Any = True,
        border_color: str | None = None,
        radius: float = 6.0,
        transition: float | None = None,
    ) -> None:
        self.value_signal = value if isinstance(value, Signal) else Signal(str(value))
        self.error_signal = error if isinstance(error, Signal) else Signal(str(error))
        self.required = bool(required)
        from pywing.ui.signal import combine
        from pywing.ui.theme import themed

        border_default = themed("#cbd5e1", "#3a3a42") if border_color is None else border_color
        self._clear_error_on_change = bool(clear_error_on_change)
        self._user_on_change = on_change

        def handle_change(text: str) -> None:
            if self._clear_error_on_change and str(self.error_signal.value).strip():
                self.error_signal.set("")
            if self._user_on_change is not None:
                self._user_on_change(text)

        self.input: TextInput = TextInput(
            self.value_signal,
            on_change=handle_change,
            on_submit=on_submit,
            placeholder=placeholder,
            font_size=font_size,
            height=height,
            width="fill",
            enabled=enabled,
            border_color=combine(
                self.error_signal,
                border_default,
                lambda msg, bc: "#dc2626" if str(msg).strip() else bc,
            ),
            border_width=1.0,
            radius=radius,
            transition=transition,
        )
        error_text = Text(
            self.error_signal,
            font_size=12.0,
            color="#dc2626",
            wrap=True,
            visible=self.error_signal.map(lambda msg: bool(str(msg).strip())),
            width="fill",
        )

        children: list[Element] = []
        if label:
            label_children: list[Element] = [
                Text(label, font_size=font_size - 1, font_weight=600, color=themed("#1e293b", "#f1f5f9"))
            ]
            if self.required:
                label_children.append(Text("*", font_size=font_size, color="#dc2626"))
            children.append(Row(*label_children, gap=2.0, align="center"))
        children.extend([self.input, error_text])
        super().__init__(
            *children,
            gap=6.0,
            width=width,
        )

    def set_error(self, message: str) -> None:
        self.error_signal.set(str(message or ""))

    def validate(
        self,
        predicate: Callable[[str], str | None] | None = None,
    ) -> str:
        """Validate current value, update error state, and return error message."""
        text = str(self.value_signal.value or "")
        message = ""
        if self.required and not text.strip():
            message = "不能为空"
        elif predicate is not None:
            message = str(predicate(text) or "")
        self.set_error(message)
        return message
