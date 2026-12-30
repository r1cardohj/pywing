"""Backend adapter tying ``UiBuilder`` to ``HostUiContext``."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from pywing.automation_driver import unregister_automation_driver
from pywing.host.context import HostUiContext, load_host_library
from pywing.ui.builder import UiBuilder
from pywing.ui.view import NativeView

logger = logging.getLogger("pywing.host.backend")


class HostNativeBackend:
    """Native-host counterpart of the removed Python Win32 backend."""

    def __init__(
        self,
        hwnd: int,
        view: NativeView,
        *,
        host_ptr: int,
        context: HostUiContext | None = None,
        post: Callable[[Callable[[], Any]], Any],
        dll: Any = None,
        attach: bool = True,
    ) -> None:
        self.hwnd = int(hwnd)
        self.host_ptr = int(host_ptr)
        self.context: HostUiContext | None = context or HostUiContext(
            load_host_library(dll), self.host_ptr
        )
        self._post = post
        self.automation_driver: Any = None
        self.builder = UiBuilder(
            self.context,
            post=post,
            changed=self.invalidate,
        )
        if attach:
            self.builder.attach(view)
            self.paint()

    def invalidate(self) -> None:
        if self.context is not None:
            self.context.request_redraw()

    request_redraw = invalidate

    def drain_events(self) -> int:
        if self.context is None:
            return 0
        dispatched = 0
        skip_sequence: int | None = None
        for event in self.context.take_events():
            if skip_sequence is not None:
                if event.sequence == skip_sequence:
                    continue
                skip_sequence = None
            try:
                if self.builder.dispatch(event):
                    skip_sequence = event.sequence
                dispatched += 1
            except Exception:  # noqa: BLE001 — user handlers must not break the UI loop
                logger.exception("native UI event handler failed")
        return dispatched

    def paint(self) -> Any:
        if self.context is None:
            return None
        result = self.context.frame()
        self.drain_events()
        return result

    def node_bounds(self, node: int) -> dict[str, float]:
        if self.context is None:
            raise RuntimeError("native UI context is closed")
        return self.context.node_bounds(node)

    def focused_node(self) -> int:
        return self.context.focused_node() if self.context is not None else 0

    def destroy(self) -> None:
        unregister_automation_driver(self.hwnd)
        self.builder.close()
