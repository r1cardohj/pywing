from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from typing import Any

import win32api
import win32con
import win32gui

from pywing.automation_driver import (
    register_automation_driver,
    unregister_automation_driver,
)
from pywing.platforms.win.ime import WindowsIme
from pywing.platforms.win.native_ui import (
    POINTER_LEAVE,
    NativeUi,
    NativeUiContext,
)
from pywing.startup_trace import trace as _trace
from pywing.ui.builder import UiBuilder
from pywing.ui.view import NativeView

logger = logging.getLogger("pywing.win.ui")

POINTER_DOWN = 1
POINTER_MOVE = 2
POINTER_UP = 3
POINTER_CANCEL = 4

MOD_SHIFT = 1
MOD_CTRL = 2
MOD_ALT = 4
MOD_REPEAT = 1 << 20

FEEDBACK_HANDLED = 1 << 0
FEEDBACK_NEEDS_FRAME = 1 << 1
FEEDBACK_CAPTURE_POINTER = 1 << 3
FEEDBACK_RELEASE_POINTER = 1 << 4

WM_MOUSEHWHEEL = 0x020E
WM_MOUSELEAVE = getattr(win32con, "WM_MOUSELEAVE", 0x02A3)
_TME_LEAVE = 0x00000002


class _TrackMouseEvent(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("hwndTrack", ctypes.c_void_p),
        ("dwHoverTime", ctypes.c_uint32),
    ]


_user32 = ctypes.windll.user32
_track_mouse_event = getattr(_user32, "TrackMouseEvent", None)
if _track_mouse_event is not None:
    _track_mouse_event.argtypes = [ctypes.POINTER(_TrackMouseEvent)]
    _track_mouse_event.restype = ctypes.c_bool

_get_dpi_for_window = getattr(_user32, "GetDpiForWindow", None)
if _get_dpi_for_window is not None:
    _get_dpi_for_window.argtypes = [ctypes.c_void_p]
    _get_dpi_for_window.restype = ctypes.c_uint


def _scale(hwnd: int) -> float:
    if _get_dpi_for_window is None:
        return 1.0
    return (_get_dpi_for_window(ctypes.c_void_p(hwnd)) or 96) / 96.0


def _coordinate(value: int) -> int:
    return ctypes.c_short(value & 0xFFFF).value


class NativeUiBackend:
    def __init__(
        self,
        hwnd: int,
        view: NativeView,
        *,
        dll: Any,
        width: int,
        height: int,
        post: Callable[[Callable[[], Any]], Any],
    ) -> None:
        self.hwnd = hwnd
        self._post = post
        self.scale = _scale(hwnd)
        _trace("native-backend-create-context-begin")
        self.context: NativeUiContext | None = NativeUi(dll).create(
            hwnd, width, height, self.scale
        )
        _trace("native-backend-context-ready")
        self._high_surrogate: int | None = None
        self._tracking_mouse_leave = False
        self.ime = WindowsIme(hwnd, self.context, self.scale)
        self.builder = UiBuilder(
            self.context,
            post=post,
            changed=self.invalidate,
        )
        try:
            _trace("native-builder-attach-begin")
            self.builder.attach(view)
            _trace("native-builder-attach-complete")
            _trace("native-first-paint-begin")
            self.paint()
            _trace("native-first-paint-complete")
            from pywing.platforms.win.automation_driver import NativeAutomationDriver

            self.automation_driver = NativeAutomationDriver(self, post)
            register_automation_driver(hwnd, self.automation_driver)
        except Exception:
            self.destroy()
            raise

    def invalidate(self) -> None:
        if win32gui.IsWindow(self.hwnd):
            win32gui.InvalidateRect(self.hwnd, None, False)

    def resize(self, width: int, height: int) -> None:
        if self.context is None:
            return
        self.scale = _scale(self.hwnd)
        self.ime.scale = self.scale
        self.ime._last_rect = None
        self.context.resize(max(1, width), max(1, height), self.scale)
        _trace("native-backend-resize-complete")
        self.ime.position()
        _trace("native-backend-ime-position-complete")

    def handle_message(self, message: int, wparam: int, lparam: int) -> bool:
        if self.context is None:
            return False
        event_types = {
            win32con.WM_MOUSEMOVE: POINTER_MOVE,
            win32con.WM_LBUTTONDOWN: POINTER_DOWN,
            win32con.WM_LBUTTONUP: POINTER_UP,
        }
        if message == win32con.WM_CAPTURECHANGED:
            feedback = self.context.pointer(POINTER_CANCEL, 0, 0)
        elif message == WM_MOUSELEAVE:
            self._tracking_mouse_leave = False
            feedback = self.context.pointer(POINTER_LEAVE, 0.0, 0.0)
        elif message in (win32con.WM_SETFOCUS, win32con.WM_KILLFOCUS):
            feedback = self.context.focus(message == win32con.WM_SETFOCUS)
        elif message in event_types:
            if message == win32con.WM_MOUSEMOVE:
                self._track_leave()
            if message == win32con.WM_LBUTTONDOWN:
                try:
                    win32gui.SetFocus(self.hwnd)
                except win32gui.error:
                    pass
            feedback = self.context.pointer(
                event_types[message],
                _coordinate(lparam) / self.scale,
                _coordinate(lparam >> 16) / self.scale,
                1 if message in (win32con.WM_LBUTTONDOWN, win32con.WM_LBUTTONUP) else 0,
            )
        elif message in (win32con.WM_KEYDOWN, win32con.WM_KEYUP):
            if getattr(self.ime, "composing", False):
                return False
            modifiers = self._modifiers(repeat=bool(lparam & (1 << 30)))
            feedback = self.context.key(
                int(wparam), modifiers, down=message == win32con.WM_KEYDOWN
            )
        elif message in (win32con.WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
            point = win32gui.ScreenToClient(
                self.hwnd, (_coordinate(lparam), _coordinate(lparam >> 16))
            )
            wheel_delta = _coordinate(int(wparam) >> 16)
            if message == win32con.WM_MOUSEWHEEL:
                feedback = self.context.wheel(
                    point[0] / self.scale,
                    point[1] / self.scale,
                    0.0,
                    -wheel_delta * 0.4,
                    self._modifiers(),
                )
            else:
                feedback = self.context.wheel(
                    point[0] / self.scale,
                    point[1] / self.scale,
                    wheel_delta * 0.4,
                    0.0,
                    self._modifiers(),
                )
        elif message == win32con.WM_CHAR:
            unit = int(wparam)
            if unit < 32 or unit == 127:
                return False
            if 0xD800 <= unit <= 0xDBFF:
                self._high_surrogate = unit
                return True
            if 0xDC00 <= unit <= 0xDFFF and self._high_surrogate is not None:
                codepoint = (
                    0x10000
                    + ((self._high_surrogate - 0xD800) << 10)
                    + (unit - 0xDC00)
                )
                self._high_surrogate = None
                text = chr(codepoint)
            else:
                self._high_surrogate = None
                text = chr(unit)
            feedback = self.context.text(text)
        else:
            return False
        if feedback.flags & FEEDBACK_CAPTURE_POINTER:
            win32gui.SetCapture(self.hwnd)
        if feedback.flags & FEEDBACK_RELEASE_POINTER:
            win32gui.ReleaseCapture()
        self.drain_events()
        if feedback.flags & FEEDBACK_NEEDS_FRAME:
            self.invalidate()
        self.ime.position()
        if message in (win32con.WM_SETFOCUS, win32con.WM_KILLFOCUS):
            return False
        return bool(feedback.flags & FEEDBACK_HANDLED)

    def _track_leave(self) -> None:
        if getattr(self, "_tracking_mouse_leave", False) or _track_mouse_event is None:
            return
        track = _TrackMouseEvent(
            cbSize=ctypes.sizeof(_TrackMouseEvent),
            dwFlags=_TME_LEAVE,
            hwndTrack=self.hwnd,
            dwHoverTime=0,
        )
        if _track_mouse_event(ctypes.byref(track)):
            self._tracking_mouse_leave = True

    @staticmethod
    def _modifiers(*, repeat: bool = False) -> int:
        modifiers = 0
        if win32api.GetKeyState(win32con.VK_SHIFT) & 0x8000:
            modifiers |= MOD_SHIFT
        if win32api.GetKeyState(win32con.VK_CONTROL) & 0x8000:
            modifiers |= MOD_CTRL
        if win32api.GetKeyState(win32con.VK_MENU) & 0x8000:
            modifiers |= MOD_ALT
        if repeat:
            modifiers |= MOD_REPEAT
        return modifiers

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

    def handle_ime_message(self, message: int, wparam: int, lparam: int) -> bool:
        return self.ime.handle_message(
            message, wparam, lparam, self._insert_ime_text, self._set_composition
        )

    def _set_composition(self, text: str, cursor: int) -> None:
        if self.context is None:
            return
        self.context.composition(text, cursor)
        self.invalidate()

    def _insert_ime_text(self, text: str) -> None:
        if self.context is None or not text:
            return
        self.context.text(text)
        self.drain_events()
        self.invalidate()

    def paint(self) -> None:
        if self.context is None:
            return
        self.context.frame()
        self.drain_events()
        self.ime.position()

    def node_bounds(self, node: int) -> dict[str, float]:
        if self.context is None:
            raise RuntimeError("native UI context is closed")
        return self.context.node_bounds(node)

    def destroy(self) -> None:
        unregister_automation_driver(self.hwnd)
        self.builder.close()
        if self.context is not None:
            self.context.destroy()
            self.context = None
