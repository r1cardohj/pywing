"""Thread-safe ctypes bindings for the C++ ``pn_host_*`` runtime ABI.

This module never imports pywin32, pythoncom, or PyObjC. UI work is executed on
the C++ UI thread via the synchronous host request queue (or the asynchronous
``pn_host_post_input`` queue) and read back by the Python worker thread.
"""

from __future__ import annotations

import ctypes as c
import json
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from pywing.ui.events import UiEvent
from pywing.ui.native import (
    FOCUS_IN,
    FOCUS_OUT,
    NativeUiContext,
    NativeUiError,
    PnUiColor,
    PnUiEvent,
    PnUiFeedback,
    PnUiFrameResult,
    PnUiInputEvent,
    PnUiRect,
    PnUiString,
    PnUiTheme,
    PnUiUpdateResult,
)
from pywing.ui.protocol import EventType
from pywing.ui.protocol import color as p_color
from pywing.ui.protocol_check import raise_if_host_error, verify_host_protocol

PN_OK = 0
PN_E_UNSUPPORTED = -5
PN_E_DEVICE_LOST = -4

PN_HOST_WEB_MESSAGE = 1
PN_HOST_WEB_NAVIGATION_STARTING = 2
PN_HOST_WEB_NAVIGATION_COMPLETED = 3
PN_HOST_WEB_NEW_WINDOW = 4
PN_HOST_WEB_RESOURCE_REQUESTED = 5
PN_HOST_TRAY_ICON = 6
PN_HOST_HOTKEY = 7
PN_HOST_MENU_COMMAND = 8
PN_HOST_CLOSE_REQUESTED = 9
PN_HOST_WINDOW_CLOSED = 10

PN_HOST_WINDOW_SHOW = 1
PN_HOST_WINDOW_HIDE = 2
PN_HOST_WINDOW_FOCUS = 3
PN_HOST_WINDOW_CLOSE = 4
PN_HOST_WINDOW_FORCE_CLOSE = 5
PN_HOST_WINDOW_MINIMIZE = 6
PN_HOST_WINDOW_MAXIMIZE = 7
PN_HOST_WINDOW_RESTORE = 8
PN_HOST_WINDOW_FULLSCREEN = 9
PN_HOST_WINDOW_DECORATIONS = 10
PN_HOST_WINDOW_RESIZABLE = 11
PN_HOST_WINDOW_ALWAYS_ON_TOP = 12
PN_HOST_WINDOW_CENTER = 13

MAC_DYLIB_PATH = (
    Path(__file__).resolve().parents[1]
    / "platforms"
    / "mac"
    / "bin"
    / "pywing_native.dylib"
)

_DLL_DIRECTORY_HANDLES: list[Any] = []
_MAC_LIBRARY: Any = None


class PnHostWebEvent(c.Structure):
    _fields_ = [
        ("type", c.c_int32),
        ("window", c.c_void_p),
        ("text", c.c_char_p),
        ("source", c.c_char_p),
        ("args", c.c_void_p),
        ("request_id", c.c_uint64),
    ]


class PnHostWebEventBatch(c.Structure):
    _fields_ = [
        ("events", c.POINTER(PnHostWebEvent)),
        ("count", c.c_size_t),
    ]


def _bind_fn(dll: Any, name: str, argtypes: list[Any], restype: Any) -> Any:
    fn = getattr(dll, name, None)
    if fn is None:
        return None
    try:
        fn.argtypes = argtypes
        fn.restype = restype
    except (AttributeError, TypeError):
        pass
    return fn


def _bind_window_abi(dll: Any) -> Any:
    d = dll
    if getattr(d, "_pywing_window_abi_bound", False):
        return d
    h = c.c_void_p
    _bind_fn(d, "pn_host_window_is_alive", [h], c.c_int)
    _bind_fn(
        d, "pn_host_window_info_json", [h, c.POINTER(c.c_void_p)], c.c_int32
    )
    _bind_fn(d, "pn_host_window_set_title", [h, c.c_char_p], c.c_int32)
    _bind_fn(
        d,
        "pn_host_window_set_content_size",
        [h, c.c_int, c.c_int],
        c.c_int32,
    )
    _bind_fn(
        d,
        "pn_host_window_set_rect",
        [h, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int],
        c.c_int32,
    )
    _bind_fn(d, "pn_host_window_action", [h, c.c_int, c.c_int], c.c_int32)
    _bind_fn(
        d,
        "pn_host_window_set_limits",
        [h, c.c_int, c.c_int, c.c_int],
        c.c_int32,
    )
    _bind_fn(d, "pn_host_window_set_appearance", [h, c.c_char_p], c.c_int32)
    _bind_fn(d, "pn_host_window_set_icon", [h, c.c_char_p], c.c_int32)
    _bind_fn(d, "pn_host_window_set_material", [h, c.c_char_p], c.c_int32)
    _bind_fn(d, "pn_host_take_last_error", [h, c.c_char_p, c.c_uint32], c.c_int32)
    _bind_fn(
        d,
        "pn_host_window_client_to_screen",
        [h, c.c_double, c.c_double, c.POINTER(c.c_int), c.POINTER(c.c_int)],
        c.c_int32,
    )
    _bind_fn(
        d,
        "pn_host_dialog",
        [h, c.c_int, c.c_char_p, c.c_char_p, c.c_char_p, c.POINTER(c.c_void_p)],
        c.c_int32,
    )
    _bind_fn(
        d, "pn_host_notification", [h, c.c_char_p, c.c_char_p], c.c_int32
    )
    try:
        d._pywing_window_abi_bound = True
    except (AttributeError, TypeError):
        pass
    return d


def bind_webview_host_abi(dll: Any) -> Any:
    d = bind_host_abi(dll)
    _bind_window_abi(d)
    if getattr(d, "_pywing_webview_abi_bound", False):
        return d
    h = c.c_void_p
    d.pn_host_webview_create.argtypes = [
        h,
        c.c_char_p,
        c.c_int,
        c.c_int,
        c.c_char_p,
        c.c_char_p,
        c.c_char_p,
        c.c_int,
    ]
    d.pn_host_webview_create.restype = c.c_int32
    d.pn_host_webview_navigate.argtypes = [h, c.c_char_p]
    d.pn_host_webview_navigate.restype = c.c_int32
    d.pn_host_webview_reload.argtypes = [h]
    d.pn_host_webview_reload.restype = c.c_int32
    d.pn_host_webview_execute_script.argtypes = [h, c.c_char_p]
    d.pn_host_webview_execute_script.restype = c.c_int32
    d.pn_host_webview_post_message.argtypes = [h, c.c_char_p]
    d.pn_host_webview_post_message.restype = c.c_int32
    d.pn_host_webview_document_uri.argtypes = [h, c.POINTER(c.c_void_p)]
    d.pn_host_webview_document_uri.restype = c.c_int32
    d.pn_host_webview_capture_preview.argtypes = [h, c.c_char_p]
    d.pn_host_webview_capture_preview.restype = c.c_int32
    d.pn_host_webview_set_zoom.argtypes = [h, c.c_float]
    d.pn_host_webview_set_zoom.restype = c.c_int32
    d.pn_host_webview_show_devtools.argtypes = [h]
    d.pn_host_webview_show_devtools.restype = c.c_int32
    d.pn_host_webview_close.argtypes = [h]
    d.pn_host_webview_close.restype = c.c_int32
    d.pn_host_webview_set_background_mode.argtypes = [h, c.c_int]
    d.pn_host_webview_set_background_mode.restype = c.c_int32
    d.pn_host_webview_set_visible.argtypes = [h, c.c_int]
    d.pn_host_webview_set_visible.restype = c.c_int32
    d.pn_host_webview_set_background.argtypes = [
        h,
        c.c_int,
        c.c_int,
        c.c_int,
    ]
    d.pn_host_webview_set_background.restype = c.c_int32
    d.pn_host_webview_take_events.argtypes = [
        h,
        c.POINTER(c.POINTER(PnHostWebEventBatch)),
    ]
    d.pn_host_webview_take_events.restype = c.c_size_t
    d.pn_host_webview_release_events.argtypes = [
        h,
        c.POINTER(PnHostWebEventBatch),
    ]
    d.pn_host_webview_release_events.restype = None
    d.pn_host_webview_complete_navigation.argtypes = [
        h,
        c.c_uint64,
        c.c_int,
    ]
    d.pn_host_webview_complete_navigation.restype = c.c_int32
    d.pn_host_webview_complete_resource.argtypes = [
        h,
        c.c_uint64,
        c.c_int,
        c.c_char_p,
        c.c_char_p,
    ]
    d.pn_host_webview_complete_resource.restype = c.c_int32
    d.pn_host_menu_popup_at_cursor.argtypes = [h, c.c_char_p]
    d.pn_host_menu_popup_at_cursor.restype = c.c_int
    d.pn_host_menu_popup.argtypes = [h, c.c_char_p, c.c_int, c.c_int, c.c_int]
    d.pn_host_menu_popup.restype = c.c_int
    d.pn_host_menu_item_state.argtypes = [
        h, c.c_uint32, c.c_int, c.c_int, c.c_int, c.c_int,
    ]
    d.pn_host_menu_item_state.restype = c.c_int32
    d.pn_host_menu_bar_set.argtypes = [h, c.c_char_p]
    d.pn_host_menu_bar_set.restype = c.c_int32
    d.pn_host_webview_set_browser_accelerator_keys.argtypes = [h, c.c_int]
    d.pn_host_webview_set_browser_accelerator_keys.restype = c.c_int32
    d.pn_host_tray_add.argtypes = [h, c.c_char_p, c.c_char_p]
    d.pn_host_tray_add.restype = c.c_int32
    d.pn_host_tray_remove.argtypes = [h]
    d.pn_host_tray_remove.restype = c.c_int32
    d.pn_host_register_hotkey.argtypes = [h, c.c_int, c.c_int, c.c_int]
    d.pn_host_register_hotkey.restype = c.c_int32
    d.pn_host_unregister_hotkey.argtypes = [h, c.c_int]
    d.pn_host_unregister_hotkey.restype = c.c_int32
    d.pn_host_splash_start.argtypes = [h, c.c_char_p, c.c_char_p]
    d.pn_host_splash_start.restype = c.c_int32
    d.pn_host_splash_stop.argtypes = [h]
    d.pn_host_splash_stop.restype = c.c_int32
    d.pn_host_clipboard_text.argtypes = [h]
    d.pn_host_clipboard_text.restype = c.c_void_p
    d.pn_host_set_clipboard_text.argtypes = [h, c.c_char_p]
    d.pn_host_set_clipboard_text.restype = c.c_int32
    d._pywing_webview_abi_bound = True
    return d


def bind_host_abi(dll: Any) -> Any:
    if getattr(dll, "_pywing_host_abi_bound", False):
        return _bind_window_abi(dll)
    d = dll

    d.pn_host_create_window.argtypes = [c.c_char_p, c.c_int, c.c_int, c.c_float]
    d.pn_host_create_window.restype = c.c_void_p
    d.pn_host_hwnd.argtypes = [c.c_void_p]
    d.pn_host_hwnd.restype = c.c_void_p
    d.pn_host_run_loop.argtypes = [c.c_void_p]
    d.pn_host_run_loop.restype = c.c_int
    d.pn_host_post_apply.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t]
    d.pn_host_post_apply.restype = None
    d.pn_host_take_events.argtypes = [
        c.c_void_p,
        c.POINTER(c.POINTER(PnUiEvent)),
    ]
    d.pn_host_take_events.restype = c.c_size_t
    d.pn_host_release_events.argtypes = [c.c_void_p, c.POINTER(PnUiEvent)]
    d.pn_host_release_events.restype = None
    d.pn_host_post_theme.argtypes = [c.c_void_p, c.POINTER(PnUiTheme)]
    d.pn_host_post_theme.restype = None
    d.pn_host_should_quit.argtypes = [c.c_void_p]
    d.pn_host_should_quit.restype = c.c_int
    d.pn_host_post_quit.argtypes = [c.c_void_p]
    d.pn_host_post_quit.restype = None
    d.pn_host_destroy.argtypes = [c.c_void_p]
    d.pn_host_destroy.restype = None
    d.pn_host_free.argtypes = [c.c_void_p]
    d.pn_host_free.restype = None
    d.pn_host_app_quitting.argtypes = []
    d.pn_host_app_quitting.restype = c.c_int
    d.pn_host_create_child_window.argtypes = [c.c_void_p, c.c_char_p, c.c_int, c.c_int]
    d.pn_host_create_child_window.restype = c.c_void_p
    d.pn_host_set_close_interception.argtypes = [c.c_void_p, c.c_int]
    d.pn_host_set_close_interception.restype = c.c_int32

    d.pn_host_apply_sync.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t]
    d.pn_host_apply_sync.restype = PnUiUpdateResult
    d.pn_host_frame_sync.argtypes = [c.c_void_p]
    d.pn_host_frame_sync.restype = PnUiFrameResult
    if getattr(d, "pn_host_input_sync", None) is not None:
        d.pn_host_input_sync.argtypes = [c.c_void_p, c.POINTER(PnUiInputEvent)]
        d.pn_host_input_sync.restype = PnUiFeedback
    d.pn_host_post_input.argtypes = [c.c_void_p, c.POINTER(PnUiInputEvent)]
    d.pn_host_post_input.restype = c.c_int32
    d.pn_host_snapshot_json.argtypes = [
        c.c_void_p,
        c.c_int,
        c.POINTER(c.c_void_p),
    ]
    d.pn_host_snapshot_json.restype = c.c_int32
    d.pn_host_free_string.argtypes = [c.c_void_p, c.c_void_p]
    d.pn_host_free_string.restype = None
    d.pn_host_node_bounds.argtypes = [
        c.c_void_p,
        c.c_uint64,
        c.POINTER(PnUiRect),
    ]
    d.pn_host_node_bounds.restype = c.c_int32
    d.pn_host_caret_rect.argtypes = [
        c.c_void_p,
        c.c_uint64,
        c.POINTER(PnUiRect),
    ]
    d.pn_host_caret_rect.restype = c.c_int32
    d.pn_host_get_focused_node.argtypes = [c.c_void_p]
    d.pn_host_get_focused_node.restype = c.c_uint64
    d.pn_host_focus_node.argtypes = [c.c_void_p, c.c_uint64]
    d.pn_host_focus_node.restype = c.c_int32
    d.pn_host_set_theme.argtypes = [c.c_void_p, c.POINTER(PnUiTheme)]
    d.pn_host_set_theme.restype = c.c_int32
    d.pn_host_capture_png_utf8.argtypes = [c.c_void_p, c.c_char_p]
    d.pn_host_capture_png_utf8.restype = c.c_int32
    d.pn_host_request_redraw.argtypes = [c.c_void_p]
    d.pn_host_request_redraw.restype = None

    if getattr(d, "pn_ui_get_default_theme", None) is not None:
        d.pn_ui_get_default_theme.argtypes = [c.POINTER(PnUiTheme)]
        d.pn_ui_get_default_theme.restype = None
    if getattr(d, "pn_ui_get_features", None) is not None:
        d.pn_ui_get_features.argtypes = []
        d.pn_ui_get_features.restype = c.c_uint32

    _bind_window_abi(d)
    d._pywing_host_abi_bound = True
    return d


def load_host_library(dll: Any = None) -> Any:
    """Return a ``ctypes`` library exposing ``pn_host_*`` and ``pn_ui_*``.

    Inside ``pywing_host.exe`` the exports live on the executable module itself.
    On Windows the package ``pywing_native.dll`` and on macOS
    ``pywing_native.dylib`` are loaded.
    """
    global _MAC_LIBRARY
    if dll is not None:
        return bind_host_abi(dll)

    if sys.platform == "darwin":
        if _MAC_LIBRARY is None:
            process = c.CDLL(None)
            if getattr(process, "pn_host_create_window", None) is not None:
                _MAC_LIBRARY = process
            else:
                if not MAC_DYLIB_PATH.is_file():
                    raise NativeUiError(
                        f"pywing_native.dylib not found: {MAC_DYLIB_PATH}. "
                        "Run scripts/build_native.sh."
                    )
                _MAC_LIBRARY = c.CDLL(str(MAC_DYLIB_PATH))
        return bind_webview_host_abi(_MAC_LIBRARY)

    if os.name == "nt":
        k32 = c.WinDLL("kernel32", use_last_error=True)
        k32.GetModuleHandleW.argtypes = [c.c_wchar_p]
        k32.GetModuleHandleW.restype = c.c_void_p
        k32.GetModuleFileNameW.argtypes = [
            c.c_void_p,
            c.c_wchar_p,
            c.c_uint32,
        ]
        k32.GetModuleFileNameW.restype = c.c_uint32
        handle = k32.GetModuleHandleW(None)
        if handle:
            buf = c.create_unicode_buffer(32768)
            length = k32.GetModuleFileNameW(handle, buf, len(buf))
            if length:
                exe_mod = c.CDLL(buf.value, handle=handle)
                if getattr(exe_mod, "pn_host_create_window", None) is not None:
                    return bind_webview_host_abi(exe_mod)

        from pywing.platforms.win.native import BIN_DIR, DLL_PATH

        if not DLL_PATH.is_file():
            raise NativeUiError(
                f"pywing_native.dll not found: {DLL_PATH}. "
                "Run scripts/build_native.bat."
            )
        _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(BIN_DIR)))
        lib = c.CDLL(str(DLL_PATH))
        return bind_webview_host_abi(lib)

    raise NativeUiError("C++ native host runtime is only supported on Windows and macOS")


class HostUiContext:
    """Native UI context backed by a C++ ``PnHost`` window and its queues."""

    def __init__(self, dll: Any, host: int | c.c_void_p) -> None:
        self._dll = bind_host_abi(dll)
        verify_host_protocol(self._dll)
        addr = host.value if isinstance(host, c.c_void_p) else int(host)
        self._host = c.c_void_p(int(addr or 0))
        self._closed = False
        self._input_pending = False
        self._event_lock = threading.RLock()
        self._next_buffer: deque[UiEvent] = deque()

    @property
    def host_ptr(self) -> int:
        return int(self._host.value or 0)

    @property
    def hwnd(self) -> int:
        if self._closed or not self.host_ptr:
            return 0
        return int(self._dll.pn_host_hwnd(self._host) or 0)

    @property
    def dll(self) -> Any:
        return self._dll

    def _ensure_open(self) -> None:
        if self._closed or not self.host_ptr:
            raise NativeUiError("native host context is closed")

    @staticmethod
    def _check_status(status: int, operation: str) -> None:
        if status < 0:
            raise NativeUiError(f"{operation} failed: status {status}")

    def apply(self, operations: bytes) -> PnUiUpdateResult:
        self._ensure_open()
        buffer = c.create_string_buffer(operations)
        result = self._dll.pn_host_apply_sync(self._host, buffer, len(operations))
        raise_if_host_error(self._dll, self._host, "UI transaction")
        return result

    def resize(self, width: int, height: int, scale: float = 1.0) -> None:
        hwnd = self.hwnd
        if not hwnd:
            raise NativeUiError("native host window is closed")
        if sys.platform == "darwin":
            fn = getattr(self._dll, "pn_host_window_set_content_size", None)
            if fn is not None:
                status = int(
                    fn(self._host, max(1, int(width)), max(1, int(height))) or 0
                )
                self._check_status(status, "window set_content_size")
                return
        from pywing.host.window_ops import set_client_size

        set_client_size(hwnd, max(1, int(width)), max(1, int(height)))

    def _post_input(self, event: PnUiInputEvent, operation: str) -> PnUiFeedback:
        self._ensure_open()
        sync_fn = getattr(self._dll, "pn_host_input_sync", None)
        if sync_fn is not None:
            feedback = sync_fn(self._host, c.byref(event))
            feedback.struct_size = c.sizeof(PnUiFeedback)
            return feedback
        status = self._dll.pn_host_post_input(self._host, c.byref(event))
        self._check_status(status, operation)
        self._input_pending = True
        return PnUiFeedback(struct_size=c.sizeof(PnUiFeedback))

    def pointer(
        self, event_type: int, x: float, y: float, button: int = 0
    ) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=event_type,
            timestamp_ns=time.monotonic_ns(),
            x=x,
            y=y,
            button=button,
        )
        return self._post_input(event, "UI input")

    def key(self, key: int, modifiers: int = 0, *, down: bool = True) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=6 if down else 7,
            timestamp_ns=time.monotonic_ns(),
            key=key,
            modifiers=modifiers,
        )
        return self._post_input(event, "UI key input")

    def focus(self, focused: bool) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=FOCUS_IN if focused else FOCUS_OUT,
            timestamp_ns=time.monotonic_ns(),
        )
        return self._post_input(event, "UI focus input")

    def text(self, text: str) -> PnUiFeedback:
        encoded = text.encode("utf-8")
        buffer = c.create_string_buffer(encoded)
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=8,
            timestamp_ns=time.monotonic_ns(),
            text=PnUiString(c.addressof(buffer), len(encoded)),
        )
        return self._post_input(event, "UI text input")

    def wheel(
        self, x: float, y: float, delta_x: float, delta_y: float, modifiers: int = 0
    ) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=5,
            timestamp_ns=time.monotonic_ns(),
            x=x,
            y=y,
            delta_x=delta_x,
            delta_y=delta_y,
            modifiers=modifiers,
        )
        return self._post_input(event, "UI wheel input")

    def composition(self, text: str, cursor: int) -> PnUiFeedback:
        encoded = text.encode("utf-8")
        buffer = c.create_string_buffer(encoded)
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=9,
            timestamp_ns=time.monotonic_ns(),
            key=cursor,
            text=PnUiString(c.addressof(buffer), len(encoded)),
        )
        return self._post_input(event, "UI composition input")

    def _flush_posted_input(self) -> None:
        if self._input_pending:
            self._input_pending = False
            if not self._dll.pn_host_should_quit(self._host):
                self._dll.pn_host_frame_sync(self._host)

    def take_events(self) -> list[UiEvent]:
        """Drain all pending host events in one ``take``/``release`` batch."""
        self._ensure_open()
        with self._event_lock:
            self._flush_posted_input()
            pointer = c.POINTER(PnUiEvent)()
            count = self._dll.pn_host_take_events(self._host, c.byref(pointer))
            if count == 0 or not pointer:
                return []
            events: list[UiEvent] = []
            try:
                for index in range(count):
                    raw = pointer[index]
                    events.append(
                        UiEvent(
                            type=EventType(raw.type),
                            node=int(raw.node),
                            sequence=int(raw.sequence),
                            detail=int(raw.detail),
                            value=NativeUiContext._decode_value(raw.value),
                        )
                    )
            finally:
                self._dll.pn_host_release_events(self._host, pointer)
            return events

    def next_event(self) -> UiEvent | None:
        with self._event_lock:
            if self._next_buffer:
                return self._next_buffer.popleft()
            batch = self.take_events()
            if not batch:
                return None
            self._next_buffer.extend(batch)
            return self._next_buffer.popleft()

    def features(self) -> int:
        fn = getattr(self._dll, "pn_ui_get_features", None)
        return int(fn()) if fn is not None else 0

    def focused_node(self) -> int:
        self._ensure_open()
        return int(self._dll.pn_host_get_focused_node(self._host) or 0)

    def focus_node(self, node: int) -> None:
        self._ensure_open()
        status = self._dll.pn_host_focus_node(self._host, int(node))
        self._check_status(status, "UI focus node")
        self.request_redraw()

    def frame(self) -> PnUiFrameResult:
        self._ensure_open()
        result = self._dll.pn_host_frame_sync(self._host)
        raise_if_host_error(
            self._dll, self._host, "UI frame", ignore_device_lost=True
        )
        return result

    def node_bounds(self, node: int) -> dict[str, float]:
        self._ensure_open()
        rect = PnUiRect()
        status = self._dll.pn_host_node_bounds(
            self._host, int(node), c.byref(rect)
        )
        self._check_status(status, "UI node bounds")
        return {
            "x": float(rect.x),
            "y": float(rect.y),
            "width": float(rect.width),
            "height": float(rect.height),
        }

    def caret_rect(self, node: int) -> dict[str, float]:
        self._ensure_open()
        rect = PnUiRect()
        status = self._dll.pn_host_caret_rect(
            self._host, int(node), c.byref(rect)
        )
        self._check_status(status, "UI caret rect")
        return {
            "x": float(rect.x),
            "y": float(rect.y),
            "width": float(rect.width),
            "height": float(rect.height),
        }

    def snapshot_json(self, *, full: bool = True) -> str:
        self._ensure_open()
        out = c.c_void_p()
        status = self._dll.pn_host_snapshot_json(
            self._host, 1 if full else 0, c.byref(out)
        )
        if status < 0 or not out.value:
            raise NativeUiError(f"UI snapshot failed: status {status}")
        try:
            return c.string_at(out.value).decode("utf-8")
        finally:
            self._dll.pn_host_free_string(self._host, out)

    def snapshot(self) -> list[dict[str, Any]]:
        data = json.loads(self.snapshot_json(full=True))
        return data if isinstance(data, list) else []

    def set_theme(self, theme: Any) -> bool:
        self._ensure_open()
        from pywing.ui.theme import set_current_theme

        set_current_theme(theme)

        def to_color(value: Any) -> PnUiColor:
            from pywing.ui.protocol import Color

            resolved = value if isinstance(value, Color) else p_color(value)
            return PnUiColor(resolved.r, resolved.g, resolved.b, resolved.a)

        native = PnUiTheme(
            struct_size=c.sizeof(PnUiTheme),
            window_background=to_color(theme.window_background),
            surface_background=to_color(theme.surface_background),
            input_background=to_color(theme.input_background),
            text_primary=to_color(theme.text_primary),
            text_secondary=to_color(theme.text_secondary),
            accent=to_color(theme.accent),
            border=to_color(theme.border),
            disabled_border=to_color(theme.disabled_border),
            selection_background=to_color(theme.selection_background),
            scrollbar_thumb=to_color(theme.scrollbar_thumb),
            scrollbar_thumb_active=to_color(theme.scrollbar_thumb_active),
            focus_ring_width=float(theme.focus_ring_width),
            border_width=float(theme.border_width),
        )
        status = self._dll.pn_host_set_theme(self._host, c.byref(native))
        self._check_status(status, "UI set_theme")
        return True

    def capture_png(self, path: str | Path) -> None:
        self._ensure_open()
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        status = self._dll.pn_host_capture_png_utf8(
            self._host, str(target).encode("utf-8")
        )
        self._check_status(status, "UI screenshot")

    def request_redraw(self) -> None:
        if self._closed or not self.host_ptr:
            return
        self._dll.pn_host_request_redraw(self._host)

    def destroy(self) -> None:
        """Detach this Python wrapper; C++ owns ``PnHost`` teardown."""
        self._closed = True
        self._next_buffer.clear()


__all__ = [
    "HostUiContext",
    "MAC_DYLIB_PATH",
    "PN_HOST_WINDOW_ALWAYS_ON_TOP",
    "PN_HOST_WINDOW_CENTER",
    "PN_HOST_WINDOW_CLOSE",
    "PN_HOST_WINDOW_DECORATIONS",
    "PN_HOST_WINDOW_FOCUS",
    "PN_HOST_WINDOW_FORCE_CLOSE",
    "PN_HOST_WINDOW_FULLSCREEN",
    "PN_HOST_WINDOW_HIDE",
    "PN_HOST_WINDOW_MAXIMIZE",
    "PN_HOST_WINDOW_MINIMIZE",
    "PN_HOST_WINDOW_RESIZABLE",
    "PN_HOST_WINDOW_RESTORE",
    "PN_HOST_WINDOW_SHOW",
    "PnHostWebEvent",
    "PnHostWebEventBatch",
    "bind_host_abi",
    "bind_webview_host_abi",
    "load_host_library",
]
