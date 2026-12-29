"""macOS native UI backend: Metal rendering, AppKit input and IME.

The Objective-C++ view inside ``pywing_native.dylib`` owns the CAMetalLayer,
mouse/keyboard routing and ``NSTextInputClient``. This class wires its view
callbacks into the shared native UI engine and ``UiBuilder``.
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pywing.automation_driver import (
    register_automation_driver,
    unregister_automation_driver,
)
from pywing.startup_trace import trace as _trace
from pywing.ui.automation import NativeAutomationDriver
from pywing.ui.builder import UiBuilder
from pywing.ui.native import (
    FEEDBACK_NEEDS_FRAME,
    POINTER_CANCEL,
    POINTER_DOWN,
    POINTER_MOVE,
    POINTER_UP,
    VIEW_CALLBACK,
    VIEW_COMPOSITION,
    VIEW_DRAW,
    VIEW_KEY_DOWN,
    VIEW_KEY_UP,
    VIEW_POINTER_CANCEL,
    VIEW_POINTER_DOWN,
    VIEW_POINTER_MOVE,
    VIEW_POINTER_UP,
    VIEW_RESIZE,
    VIEW_TEXT,
    VIEW_WHEEL,
    NativeUi,
    NativeUiContext,
    NativeUiError,
)
from pywing.ui.view import NativeView

logger = logging.getLogger("pywing.mac.ui")

DYLIB_PATH = Path(__file__).resolve().parent / "bin" / "pywing_native.dylib"

_POINTER_EVENTS = {
    VIEW_POINTER_DOWN: POINTER_DOWN,
    VIEW_POINTER_MOVE: POINTER_MOVE,
    VIEW_POINTER_UP: POINTER_UP,
    VIEW_POINTER_CANCEL: POINTER_CANCEL,
}


def load_native_ui() -> NativeUi:
    if not DYLIB_PATH.is_file():
        raise NativeUiError(
            f"macOS native UI library not found: {DYLIB_PATH}\n"
            "Build it with scripts/build_native.sh (Xcode Command Line Tools)."
        )
    try:
        dll = ctypes.CDLL(str(DYLIB_PATH))
    except OSError as exc:
        raise NativeUiError(
            f"failed to load macOS native UI library: {DYLIB_PATH}\nDetails: {exc}"
        ) from exc
    return NativeUi(dll)


class NativeUiBackend:
    def __init__(
        self,
        window_id: int,
        window: Any,
        view: NativeView,
        *,
        width: int,
        height: int,
        scale: float,
        post: Callable[[Callable[[], Any]], Any],
    ) -> None:
        self.window_id = window_id
        self._post = post
        self.scale = scale
        self.context: NativeUiContext | None = None
        self._callback: Any = None
        import objc

        _trace("mac-native-backend-create-context-begin")
        self.context = load_native_ui().create(
            objc.pyobjc_id(window), max(1, width), max(1, height), scale
        )
        _trace("mac-native-backend-context-ready")
        self._callback = VIEW_CALLBACK(self._on_view_event)
        self.context.set_view_callback(self._callback)
        self.builder = UiBuilder(self.context, post=post, changed=self.invalidate)
        try:
            self.builder.attach(view)
            self.paint()
            self.automation_driver = NativeAutomationDriver(self, post)
            register_automation_driver(window_id, self.automation_driver)
        except Exception:
            self.destroy()
            raise

    def invalidate(self) -> None:
        if self.context is not None:
            self.context.request_redraw()

    def resize(self, width: int, height: int, scale: float) -> None:
        if self.context is None:
            return
        self.scale = scale if scale > 0 else 1.0
        self.context.resize(max(1, width), max(1, height), self.scale)
        self.paint()

    def _on_view_event(
        self,
        _user: Any,
        event_type: int,
        x: float,
        y: float,
        w: float,
        h: float,
        key: int,
        modifiers: int,
        text_pointer: Any,
        text_size: int,
    ) -> None:
        try:
            self._dispatch_view_event(
                event_type, x, y, w, h, key, modifiers, text_pointer, text_size
            )
        except Exception:  # noqa: BLE001 — exceptions must not cross the C boundary
            logger.exception("native UI view event failed")

    def _dispatch_view_event(
        self,
        event_type: int,
        x: float,
        y: float,
        w: float,
        h: float,
        key: int,
        modifiers: int,
        text_pointer: Any,
        text_size: int,
    ) -> None:
        if self.context is None:
            return
        if event_type == VIEW_DRAW:
            self.paint()
            return
        if event_type == VIEW_RESIZE:
            self.resize(int(round(x)), int(round(y)), w)
            return
        if event_type in _POINTER_EVENTS:
            feedback = self.context.pointer(_POINTER_EVENTS[event_type], x, y, int(key))
        elif event_type in (VIEW_KEY_DOWN, VIEW_KEY_UP):
            feedback = self.context.key(key, modifiers, down=event_type == VIEW_KEY_DOWN)
        elif event_type == VIEW_TEXT:
            feedback = self.context.text(self._decode_text(text_pointer, text_size))
        elif event_type == VIEW_COMPOSITION:
            feedback = self.context.composition(
                self._decode_text(text_pointer, text_size), key
            )
        elif event_type == VIEW_WHEEL:
            feedback = self.context.wheel(x, y, w, h, modifiers)
        else:
            return
        self.drain_events()
        if feedback.flags & FEEDBACK_NEEDS_FRAME:
            self.invalidate()

    @staticmethod
    def _decode_text(pointer: Any, size: int) -> str:
        if not pointer or not size:
            return ""
        return ctypes.string_at(pointer, size).decode("utf-8", errors="replace")

    def focused_node(self) -> int:
        return self.context.focused_node() if self.context is not None else 0

    def drain_events(self) -> None:
        while self.context is not None:
            event = self.context.next_event()
            if event is None:
                return
            try:
                self.builder.dispatch(event)
            except Exception:  # noqa: BLE001 — user handlers must not break the UI loop
                logger.exception("native UI event handler failed")

    def paint(self) -> None:
        if self.context is None:
            return
        self.context.frame()
        self.drain_events()

    def node_bounds(self, node: int) -> dict[str, float]:
        if self.context is None:
            raise RuntimeError("native UI context is closed")
        return self.context.node_bounds(node)

    def destroy(self) -> None:
        try:
            unregister_automation_driver(self.window_id)
            self.builder.close()
        finally:
            if self.context is not None:
                self.context.set_view_callback(None)
                self.context.destroy()
                self.context = None
            self._callback = None
