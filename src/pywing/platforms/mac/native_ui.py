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
    CURSOR_DEFAULT,
    CURSOR_POINTER,
    CURSOR_RESIZE_H,
    CURSOR_RESIZE_V,
    CURSOR_TEXT,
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


def _timer_target_class() -> Any:
    cls = getattr(_timer_target_class, "_cls", None)
    if cls is None:
        import objc
        from Foundation import NSObject

        class _FrameTimerTarget(NSObject):
            def initWithCallback_(self, callback: Any) -> Any:
                self = objc.super(_FrameTimerTarget, self).init()
                if self is not None:
                    self._callback = callback
                return self

            def fire_(self) -> None:
                callback = getattr(self, "_callback", None)
                if callback is not None:
                    callback()

        _timer_target_class._cls = _FrameTimerTarget
        cls = _FrameTimerTarget
    return cls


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
        self._frame_timer: Any = None
        self._frame_target: Any = None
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
        self._apply_cursor(getattr(feedback, "cursor", 0))
        self.drain_events()
        if feedback.flags & FEEDBACK_NEEDS_FRAME:
            self.invalidate()
        if getattr(feedback, "next_frame_ns", 0) > 0:
            self._schedule_next_frame(feedback.next_frame_ns)

    def _apply_cursor(self, cursor: int) -> None:
        if not cursor:
            return
        try:
            from AppKit import NSCursor

            mapping = {
                CURSOR_DEFAULT: NSCursor.arrowCursor,
                CURSOR_POINTER: NSCursor.pointingHandCursor,
                CURSOR_TEXT: NSCursor.IBeamCursor,
                CURSOR_RESIZE_H: NSCursor.resizeLeftRightCursor,
                CURSOR_RESIZE_V: NSCursor.resizeUpDownCursor,
            }
            getter = mapping.get(cursor, NSCursor.arrowCursor)
            getter().set()
        except Exception:  # noqa: BLE001 — cursor updates must not break input
            logger.debug("failed to apply native UI cursor", exc_info=True)

    def _schedule_next_frame(self, next_frame_ns: int) -> None:
        try:
            from Foundation import NSTimer

            if self._frame_timer is not None:
                self._frame_timer.invalidate()
                self._frame_timer = None
            self._frame_target = None
            if next_frame_ns > 0 and self.context is not None:
                seconds = max(0.001, min(60.0, next_frame_ns / 1e9))
                target = _timer_target_class().alloc().initWithCallback_(
                    self.on_frame_timer
                )
                self._frame_target = target
                self._frame_timer = (
                    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                        seconds, target, "fire:", None, False
                    )
                )
        except Exception:  # noqa: BLE001 — timer fallback stays idle-safe
            logger.debug("failed to schedule native UI frame timer", exc_info=True)

    def on_frame_timer(self) -> None:
        self.paint()

    @staticmethod
    def _decode_text(pointer: Any, size: int) -> str:
        if not pointer or not size:
            return ""
        return ctypes.string_at(pointer, size).decode("utf-8", errors="replace")

    def focused_node(self) -> int:
        return self.context.focused_node() if self.context is not None else 0

    def drain_events(self) -> None:
        skip_sequence: int | None = None
        while self.context is not None:
            event = self.context.next_event()
            if event is None:
                return
            if skip_sequence is not None:
                if event.sequence == skip_sequence:
                    continue
                skip_sequence = None
            try:
                if self.builder.dispatch(event):
                    skip_sequence = event.sequence
            except Exception:  # noqa: BLE001 — user handlers must not break the UI loop
                logger.exception("native UI event handler failed")

    def paint(self) -> None:
        if self.context is None:
            return
        result = self.context.frame()
        self.drain_events()
        self._schedule_next_frame(getattr(result, "next_frame_ns", 0) or 0)

    def node_bounds(self, node: int) -> dict[str, float]:
        if self.context is None:
            raise RuntimeError("native UI context is closed")
        return self.context.node_bounds(node)

    def destroy(self) -> None:
        self._schedule_next_frame(0)
        try:
            unregister_automation_driver(self.window_id)
            self.builder.close()
        finally:
            if self.context is not None:
                self.context.set_view_callback(None)
                self.context.destroy()
                self.context = None
            self._callback = None
