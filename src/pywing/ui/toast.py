"""Non-blocking overlay toast notifications."""

from __future__ import annotations

import threading

from pywing.ui.elements import Column, Element, Row, Text
from pywing.ui.signal import Signal

_KIND_COLORS = {
    "info": "#38bdf8",
    "success": "#4ade80",
    "error": "#f87171",
    "warning": "#fbbf24",
}


class Toast(Column):
    """Non-modal floating notification that does not block underlying clicks.

    Place the Toast element in the root view's tree (preferably last) and call
    ``toast.show("Saved", kind="success")``. Non-interactive overlay areas pass
    mouse clicks through to content underneath; a close button is optional.
    """

    def __init__(
        self,
        *,
        position: str = "bottom",
        closable: bool = False,
        background: str = "#1e293b",
        text_color: str = "#ffffff",
        z_index: int = 1000,
    ) -> None:
        if position not in ("bottom", "top"):
            raise ValueError("Toast position must be 'bottom' or 'top'")
        self.visible_signal = Signal(False)
        self.message = Signal("")
        self.kind_signal = Signal("info")
        self._timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()

        accent_dot = Column(
            width=8.0,
            height=8.0,
            radius=4.0,
            background=self.kind_signal.map(
                lambda k: _KIND_COLORS.get(str(k), _KIND_COLORS["info"])
            ),
            flex_shrink=0,
        )
        pill_children: list[Element] = [
            accent_dot,
            Text(self.message, font_size=13.5, font_weight=500, color=text_color, wrap=True),
        ]
        if closable:
            close_row = Row(
                Text("×", font_size=16, color="#cbd5e1"),
                width=20,
                height=20,
                align="center",
                justify="center",
                cursor="pointer",
                on_click=self.hide,
            )
            pill_children.append(close_row)

        self.pill = Row(
            *pill_children,
            gap=10,
            align="center",
            max_width=560,
            padding=(14, 10),
            background=background,
            radius=8,
            shadow=True,
            focusable=False,
        )
        pad = (16, 16, 16, 32) if position == "bottom" else (16, 32, 16, 16)
        super().__init__(
            self.pill,
            visible=self.visible_signal,
            overlay=True,
            z_index=z_index,
            x=0.0,
            y=0.0,
            width="fill",
            height="fill",
            align="center",
            justify="end" if position == "bottom" else "start",
            padding=pad,
            focusable=False,
        )

    def show(
        self,
        message: str,
        *,
        duration: float = 2.6,
        kind: str = "info",
    ) -> None:
        if kind not in _KIND_COLORS:
            raise ValueError(f"unsupported toast kind: {kind!r}")
        self.kind_signal.set(kind)
        self.message.set(str(message))
        self.visible_signal.set(True)
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if duration and duration > 0:
                timer = threading.Timer(float(duration), self.hide)
                timer.daemon = True
                self._timer = timer
                timer.start()

    def hide(self) -> None:
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
        self.visible_signal.set(False)

    def dispose(self) -> None:
        self.hide()
