"""WebView2 adapter for the C++ host driven from the Python worker thread."""

from __future__ import annotations

import ctypes as c
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pywing.events import EarlyEventBuffer, is_event_payload
from pywing.host.context import (
    PN_E_UNSUPPORTED,
    PN_OK,
    PnHostWebEventBatch,
    bind_webview_host_abi,
    load_host_library,
)
from pywing.platforms.capabilities import NotSupportedError
from pywing.ui.native import NativeUiError

logger = logging.getLogger("pywing.host.webview_backend")


@dataclass(frozen=True)
class WebHostEvent:
    type: int
    window: int
    text: str
    source: str | None
    request_id: int


class HostWebviewBackend:
    """WebView2 operations through ``pn_host_webview_*``; never calls ``pn_ui_*``."""

    def __init__(
        self,
        hwnd: int,
        *,
        host_ptr: int,
        dll: Any = None,
        bridge_js: str = "",
    ) -> None:
        self.hwnd = int(hwnd)
        self.host_ptr = int(host_ptr)
        self.dll = bind_webview_host_abi(load_host_library(dll))
        self.bridge_js = str(bridge_js or "")
        self.builder = None
        self.context = None
        self.early_events = EarlyEventBuffer()
        self.on_event: Callable[[WebHostEvent], None] | None = None
        self._created = False
        self._closed = False
        self.page_ready = False
        self.view_background = False

    @property
    def is_created(self) -> bool:
        return self._created and not self._closed

    def _ensure_open(self) -> None:
        if self._closed or not self.host_ptr:
            raise NativeUiError("webview host backend is closed")

    @staticmethod
    def _check_status(status: int, operation: str) -> None:
        if status == PN_E_UNSUPPORTED:
            raise NotSupportedError(f"{operation} is not supported by the WebView2 shim")
        if status < 0:
            raise NativeUiError(f"{operation} failed: status {status}")

    def create(
        self,
        url: str,
        *,
        devtools: bool = False,
        context_menus: bool = False,
        bridge_js: str | None = None,
        scheme: str = "pywing",
        origin: str = "pywing://localhost",
        background_mode: bool = False,
    ) -> None:
        self._ensure_open()
        bridge = self.bridge_js if bridge_js is None else bridge_js
        status = self.dll.pn_host_webview_create(
            self.host_ptr,
            str(url).encode("utf-8"),
            1 if devtools else 0,
            1 if context_menus else 0,
            bridge.encode("utf-8") if bridge else b"",
            scheme.encode("utf-8") if scheme else b"",
            origin.encode("utf-8") if origin else None,
            1 if background_mode else 0,
        )
        self._check_status(int(status), "WebView create")
        self._created = True
        self.view_background = bool(background_mode)
        self.page_ready = False

    def drain_events(self) -> int:
        """Drain host web events, releasing the C batch before handlers run."""
        self._ensure_open()
        batch = c.POINTER(PnHostWebEventBatch)()
        count = self.dll.pn_host_webview_take_events(
            self.host_ptr, c.byref(batch)
        )
        if count == 0 or not batch:
            return 0
        events: list[WebHostEvent] = []
        try:
            raw_events = batch.contents.events
            for index in range(batch.contents.count or count):
                raw = raw_events[index]
                raw_text = raw.text
                raw_source = raw.source
                events.append(
                    WebHostEvent(
                        type=int(raw.type),
                        window=int(raw.window or 0),
                        text=(
                            raw_text.decode("utf-8", errors="replace")
                            if raw_text
                            else ""
                        ),
                        source=(
                            raw_source.decode("utf-8", errors="replace")
                            if raw_source
                            else None
                        ),
                        request_id=int(raw.request_id or 0),
                    )
                )
        finally:
            self.dll.pn_host_webview_release_events(self.host_ptr, batch)

        handler = self.on_event
        if handler is None:
            return 0
        sync_types = {2, 5}
        ordered = [e for e in events if e.type in sync_types] + [
            e for e in events if e.type not in sync_types
        ]
        dispatched = 0
        for event in ordered:
            try:
                handler(event)
            except Exception:  # noqa: BLE001 — host callbacks must keep draining
                logger.exception("web host event handler failed (type=%s)", event.type)
            dispatched += 1
        return dispatched

    def paint(self) -> None:
        return None

    def navigate(self, url: str) -> None:
        self._ensure_open()
        self.page_ready = False
        self._check_status(
            int(
                self.dll.pn_host_webview_navigate(
                    self.host_ptr, str(url).encode("utf-8")
                )
            ),
            "WebView navigate",
        )

    def reload(self) -> None:
        self._ensure_open()
        self.page_ready = False
        self._check_status(
            int(self.dll.pn_host_webview_reload(self.host_ptr)), "WebView reload"
        )

    def execute_script(self, script: str) -> None:
        self._ensure_open()
        self._check_status(
            int(
                self.dll.pn_host_webview_execute_script(
                    self.host_ptr, str(script).encode("utf-8")
                )
            ),
            "WebView execute_script",
        )

    def post_message(self, payload: dict[str, Any] | str) -> None:
        self._ensure_open()
        raw = (
            payload
            if isinstance(payload, str)
            else json.dumps(payload, default=str)
        )
        self._check_status(
            int(
                self.dll.pn_host_webview_post_message(
                    self.host_ptr, raw.encode("utf-8")
                )
            ),
            "WebView post_message",
        )

    def post_response(self, payload: dict[str, Any]) -> None:
        if is_event_payload(payload) and (
            not self.is_created or not self.page_ready
        ):
            self.early_events.buffer(self.hwnd, payload)
            return
        if not self.is_created:
            return
        try:
            self.post_message(payload)
        except Exception:  # noqa: BLE001 — window may be closing
            logger.debug("failed to post WebView message", exc_info=True)

    def flush_early_events(self) -> None:
        if not self.is_created or not self.page_ready:
            return
        for payload in self.early_events.drain(self.hwnd):
            try:
                self.post_message(payload)
            except Exception:  # noqa: BLE001
                logger.debug("failed to flush early event", exc_info=True)

    def document_uri(self) -> str:
        self._ensure_open()
        out = c.c_void_p()
        status = int(
            self.dll.pn_host_webview_document_uri(
                self.host_ptr, c.byref(out)
            )
        )
        self._check_status(status, "WebView document_uri")
        if not out.value:
            return ""
        try:
            return c.string_at(out.value).decode("utf-8", errors="replace")
        finally:
            self.dll.pn_host_free_string(self.host_ptr, out)

    def capture_preview(
        self,
        path: str | Path,
        *,
        wait_timeout: float | None = None,
    ) -> str:
        self._ensure_open()
        target = Path(path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        status = int(
            self.dll.pn_host_webview_capture_preview(
                self.host_ptr, str(target).encode("utf-8")
            )
        )
        self._check_status(status, "WebView screenshot")
        if wait_timeout is not None:
            self.wait_for_capture(target, timeout=wait_timeout)
        return str(target)

    @staticmethod
    def wait_for_capture(path: str | Path, *, timeout: float = 15.0) -> str:
        target = Path(path)
        deadline = time.monotonic() + max(0.1, float(timeout))
        last_size = -1
        stable_polls = 0
        while time.monotonic() < deadline:
            if target.is_file():
                size = target.stat().st_size
                if size > 0 and size == last_size:
                    stable_polls += 1
                    if stable_polls >= 1:
                        return str(target)
                else:
                    last_size = size
                    stable_polls = 0
            time.sleep(0.04)
        raise TimeoutError(f"webview screenshot timed out after {timeout:.1f}s")

    def set_background_mode(self, background: bool) -> None:
        self._ensure_open()
        self._check_status(
            int(
                self.dll.pn_host_webview_set_background_mode(
                    self.host_ptr, 1 if background else 0
                )
            ),
            "WebView set_background_mode",
        )
        self.view_background = bool(background)

    def set_visible(self, visible: bool) -> None:
        self._ensure_open()
        self._check_status(
            int(
                self.dll.pn_host_webview_set_visible(
                    self.host_ptr, 1 if visible else 0
                )
            ),
            "WebView set_visible",
        )

    def set_background(
        self,
        rgb: tuple[int, int, int] | int,
        g: int | None = None,
        b: int | None = None,
    ) -> None:
        self._ensure_open()
        if isinstance(rgb, tuple):
            r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
        else:
            r, g, b = int(rgb), int(g or 0), int(b or 0)
        self._check_status(
            int(
                self.dll.pn_host_webview_set_background(
                    self.host_ptr, r, int(g), int(b)
                )
            ),
            "WebView set_background",
        )

    def set_zoom(self, zoom: float) -> None:
        self._ensure_open()
        self._check_status(
            int(
                self.dll.pn_host_webview_set_zoom(
                    self.host_ptr, float(zoom)
                )
            ),
            "WebView set_zoom",
        )

    def show_devtools(self) -> None:
        self._ensure_open()
        self._check_status(
            int(self.dll.pn_host_webview_show_devtools(self.host_ptr)),
            "WebView show_devtools",
        )

    def close(self) -> None:
        if not self.is_created or self._closed:
            return
        if not self.dll.pn_host_should_quit(self.host_ptr):
            self._check_status(
                int(self.dll.pn_host_webview_close(self.host_ptr)),
                "WebView close",
            )
        self._created = False
        self.page_ready = False
        self.view_background = False

    def destroy(self) -> None:
        try:
            self.close()
        finally:
            self._closed = True
            self.early_events.discard(self.hwnd)


__all__ = [
    "HostWebviewBackend",
    "WebHostEvent",
    "PN_OK",
]
