"""Pure-ctypes Win32 window operations and ``WindowController`` for the host."""

from __future__ import annotations

import ctypes as c
import logging
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any

from pywing.close_request import CloseRequestRegistry
from pywing.platforms.base import WindowController, WindowRef
from pywing.platforms.capabilities import NotSupportedError
from pywing.window import WindowNotFoundError, normalize_theme

SW_HIDE = 0
SW_SHOW = 5
SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9

WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MAXIMIZEBOX = 0x00010000
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020

WM_CLOSE = 0x0010
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
SM_CXICON = 11
SM_CYICON = 12
SM_CXSMICON = 49
SM_CYSMICON = 50
MONITOR_DEFAULTTONEAREST = 0x00000002
SPI_GETWORKAREA = 0x0030

_logger = logging.getLogger("pywing.host.window_ops")

user32 = c.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
kernel32 = c.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None


class _RECT(c.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(c.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _bind(fn: Any, argtypes: list[Any], restype: Any) -> Any:
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


if user32 is not None:
    _GetWindowRect = _bind(user32.GetWindowRect, [wintypes.HWND, c.POINTER(_RECT)], wintypes.BOOL)
    _GetClientRect = _bind(user32.GetClientRect, [wintypes.HWND, c.POINTER(_RECT)], wintypes.BOOL)
    _SetWindowPos = _bind(
        user32.SetWindowPos,
        [wintypes.HWND, wintypes.HWND, c.c_int, c.c_int, c.c_int, c.c_int, wintypes.UINT],
        wintypes.BOOL,
    )
    _AdjustWindowRectEx = _bind(
        user32.AdjustWindowRectEx,
        [c.POINTER(_RECT), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD],
        wintypes.BOOL,
    )
    _GetWindowLongW = _bind(user32.GetWindowLongW, [wintypes.HWND, c.c_int], c.c_long)
    _SetWindowLongW = _bind(
        user32.SetWindowLongW, [wintypes.HWND, c.c_int, c.c_long], c.c_long
    )
    _SetWindowTextW = _bind(user32.SetWindowTextW, [wintypes.HWND, wintypes.LPCWSTR], wintypes.BOOL)
    _GetWindowTextW = _bind(user32.GetWindowTextW, [wintypes.HWND, wintypes.LPWSTR, c.c_int], c.c_int)
    _GetWindowTextLengthW = _bind(user32.GetWindowTextLengthW, [wintypes.HWND], c.c_int)
    _IsWindow = _bind(user32.IsWindow, [wintypes.HWND], wintypes.BOOL)
    _IsWindowVisible = _bind(user32.IsWindowVisible, [wintypes.HWND], wintypes.BOOL)
    _IsIconic = _bind(user32.IsIconic, [wintypes.HWND], wintypes.BOOL)
    _IsZoomed = _bind(user32.IsZoomed, [wintypes.HWND], wintypes.BOOL)
    _ShowWindow = _bind(user32.ShowWindow, [wintypes.HWND, c.c_int], wintypes.BOOL)
    _SetForegroundWindow = _bind(user32.SetForegroundWindow, [wintypes.HWND], wintypes.BOOL)
    _GetForegroundWindow = _bind(user32.GetForegroundWindow, [], wintypes.HWND)
    _DestroyWindow = _bind(user32.DestroyWindow, [wintypes.HWND], wintypes.BOOL)
    _PostMessageW = _bind(
        user32.PostMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], wintypes.BOOL
    )
    _MonitorFromWindow = _bind(
        user32.MonitorFromWindow, [wintypes.HWND, wintypes.DWORD], wintypes.HANDLE
    )
    _GetMonitorInfoW = _bind(user32.GetMonitorInfoW, [wintypes.HANDLE, c.POINTER(_MONITORINFO)], wintypes.BOOL)
    _EnumDisplayMonitors = _bind(
        user32.EnumDisplayMonitors, [wintypes.HDC, c.c_void_p, c.c_void_p, c.c_void_p], wintypes.BOOL
    )
    _SystemParametersInfoW = _bind(
        user32.SystemParametersInfoW, [wintypes.UINT, wintypes.UINT, c.c_void_p, wintypes.UINT], wintypes.BOOL
    )
    _LoadImageW = _bind(
        user32.LoadImageW,
        [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, c.c_int, c.c_int, wintypes.UINT],
        wintypes.HANDLE,
    )
    _SendMessageW = _bind(
        user32.SendMessageW,
        [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
        c.c_ssize_t,
    )
    _GetSystemMetrics = _bind(user32.GetSystemMetrics, [c.c_int], c.c_int)
else:
    def _IsWindow(hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_window

            return is_window(int(hwnd))
        return False

    def _IsWindowVisible(hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_window_visible

            return is_window_visible(int(hwnd))
        return False

    def _IsIconic(hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_iconic

            return is_iconic(int(hwnd))
        return False

    def _IsZoomed(hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_zoomed

            return is_zoomed(int(hwnd))
        return False

    def _PostMessageW(hwnd: int, msg: int, wparam: int, lparam: int) -> bool:
        if sys.platform == "darwin" and int(msg) == WM_CLOSE:
            from pywing.host.mac_window_ops import close_window_handle

            return close_window_handle(int(hwnd), force=bool(wparam))
        return False


def _style(hwnd: int) -> int:
    return int(_GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF)


def _ex_style(hwnd: int) -> int:
    return int(_GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF)


def get_window_bounds(hwnd: int) -> dict[str, int]:
    if user32 is None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import get_window_bounds as mac_bounds

            return mac_bounds(hwnd)
        return {"x": 0, "y": 0, "width": 0, "height": 0}
    rect = _RECT()
    _GetWindowRect(hwnd, c.byref(rect))
    return {
        "x": int(rect.left),
        "y": int(rect.top),
        "width": int(rect.right - rect.left),
        "height": int(rect.bottom - rect.top),
    }


def get_client_size(hwnd: int) -> tuple[int, int]:
    if user32 is None:
        bounds = get_window_bounds(hwnd)
        return bounds["width"], bounds["height"]
    rect = _RECT()
    _GetClientRect(hwnd, c.byref(rect))
    return max(0, int(rect.right - rect.left)), max(0, int(rect.bottom - rect.top))


def set_client_size(hwnd: int, width: int, height: int) -> None:
    if user32 is None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import (
                set_client_size as mac_set_client_size,
            )

            mac_set_client_size(hwnd, width, height)
        return
    rect = _RECT(0, 0, int(width), int(height))
    _AdjustWindowRectEx(c.byref(rect), _style(hwnd), False, _ex_style(hwnd))
    _SetWindowPos(
        hwnd,
        None,
        0,
        0,
        int(rect.right - rect.left),
        int(rect.bottom - rect.top),
        SWP_NOMOVE | SWP_NOZORDER,
    )


def set_window_title(hwnd: int, title: str) -> None:
    if user32 is None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import set_window_title as mac_set_title

            mac_set_title(hwnd, title)
        return
    _SetWindowTextW(hwnd, str(title))


def get_window_title(hwnd: int) -> str:
    if user32 is None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import get_window_title as mac_get_title

            return mac_get_title(hwnd)
        return ""
    length = _GetWindowTextLengthW(hwnd)
    buf = c.create_unicode_buffer(max(1, length + 1))
    copied = _GetWindowTextW(hwnd, buf, len(buf))
    return (buf.value or "")[:copied]


def desired_window_style(decorations: bool, resizable: bool, fullscreen: bool) -> int:
    if fullscreen:
        return WS_POPUP
    if decorations:
        style = WS_OVERLAPPEDWINDOW
        if not resizable:
            style &= ~(WS_THICKFRAME | WS_MAXIMIZEBOX)
        return style
    return WS_POPUP | WS_SYSMENU | (WS_THICKFRAME if resizable else 0)


def _monitor_dict(hwnd: int | None = None) -> dict[str, int]:
    monitor = (
        _MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if hwnd
        else _MonitorFromWindow(None, MONITOR_DEFAULTTONEAREST)
    )
    info = _MONITORINFO()
    info.cbSize = c.sizeof(_MONITORINFO)
    _GetMonitorInfoW(monitor, c.byref(info))
    r = info.rcWork
    return {
        "x": int(r.left),
        "y": int(r.top),
        "width": int(r.right - r.left),
        "height": int(r.bottom - r.top),
    }


def _size_dict(size: tuple[int, int] | None) -> dict[str, int]:
    if size is None:
        return {"width": 0, "height": 0}
    return {"width": int(size[0]), "height": int(size[1])}


class HostWindowController(WindowController):
    """WindowController for the primary C++ ``PnHost`` window (no pywin32)."""

    def __init__(
        self,
        hwnd: int,
        *,
        app: Any = None,
        context: Any = None,
        host_ptr: int = 0,
        dll: Any = None,
        label: str = "main",
        webview: Any = None,
        on_background: Any = None,
        on_open: Any = None,
    ) -> None:
        self.hwnd = int(hwnd)
        self._app = app
        self._context = context
        self._host_ptr = int(host_ptr)
        self._dll = dll
        self._webview = webview
        self._on_background = on_background
        options = getattr(app, "options", None)
        self._label = (getattr(options, "label", None) or label) or "main"
        self._theme = normalize_theme(getattr(options, "theme", "system"))
        min_w = getattr(options, "min_width", None)
        min_h = getattr(options, "min_height", None)
        max_w = getattr(options, "max_width", None)
        max_h = getattr(options, "max_height", None)
        self._min_size = (
            (max(0, int(min_w or 0)), max(0, int(min_h or 0)))
            if (min_w is not None or min_h is not None)
            else None
        )
        self._max_size = (
            (max(0, int(max_w or 0)), max(0, int(max_h or 0)))
            if (max_w is not None or max_h is not None)
            else None
        )
        opt_icon = getattr(options, "icon", None)
        self._icon = str(opt_icon) if opt_icon is not None else None
        self._fullscreen = bool(getattr(options, "fullscreen", False))
        self._decorations = bool(getattr(options, "decorations", True))
        self._resizable = bool(getattr(options, "resizable", True))
        self._saved_bounds: dict[str, int] | None = None
        self._on_open = on_open
        self._icon_handles: list[int] = []
        self.close_requests = CloseRequestRegistry()
        self.window_states: dict[int, dict[str, Any]] = {}
        if self.hwnd:
            self.window_states[self.hwnd] = {
                "label": self._label,
                "host_ptr": self._host_ptr,
                "webview": self._webview,
                "min_size": self._min_size,
                "max_size": self._max_size,
                "theme": self._theme,
                "icon": self._icon,
                "fullscreen": self._fullscreen,
                "decorations": self._decorations,
                "resizable": self._resizable,
                "saved_bounds": None,
            }

    def _wstate(self, hwnd: int) -> dict[str, Any]:
        return self.window_states.get(hwnd, {})

    def _wval(self, hwnd: int, key: str, default: Any) -> Any:
        st = self.window_states.get(hwnd)
        return st.get(key, default) if st else default

    def _is_alive(self, hwnd: int) -> bool:
        return bool(hwnd and _IsWindow(hwnd))

    def resolve_window(self, ref: Any = None) -> int:
        if ref is None:
            if self._is_alive(self.hwnd):
                return self.hwnd
            for hwnd in list(self.window_states):
                if self._is_alive(hwnd):
                    return hwnd
            raise WindowNotFoundError("no open windows")
        if isinstance(ref, bool):
            raise TypeError("window must be a window id, label or None")
        if isinstance(ref, int):
            if ref in self.window_states and self._is_alive(ref):
                return ref
            raise WindowNotFoundError(f"no window with id {ref}")
        if isinstance(ref, str):
            for hwnd, st in list(self.window_states.items()):
                if st.get("label") == ref and self._is_alive(hwnd):
                    return hwnd
            raise WindowNotFoundError(f"no window with label {ref!r}")
        raise TypeError("window must be a window id, label or None")

    def _close_to_tray_enabled(self, hwnd: int) -> bool:
        if hwnd != self.hwnd or self._app is None:
            return False
        options = getattr(self._app, "options", None)
        return bool(getattr(options, "close_to_tray", False)) and getattr(
            self._app, "tray", None
        ) is not None

    def _window_host_ptr(self, hwnd: int) -> int:
        return int(self._wstate(hwnd).get("host_ptr") or self._host_ptr)

    def _notify_background(self, background: bool, hwnd: int | None = None) -> None:
        if hwnd is not None and hwnd != self.hwnd:
            return
        if self._on_background is not None:
            self._on_background(bool(background))

    def show(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        _ShowWindow(hwnd, SW_RESTORE)
        _ShowWindow(hwnd, SW_SHOW)
        _SetForegroundWindow(hwnd)

    def hide(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        _ShowWindow(hwnd, SW_HIDE)
        self._notify_background(True, hwnd)

    def close(self, window: WindowRef = None, *, force: bool = False) -> None:
        hwnd = self.resolve_window(window)
        _PostMessageW(hwnd, WM_CLOSE, 1 if force else 0, 0)

    def set_close_interception(self, enabled: bool, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self.close_requests.set_js_enabled(hwnd, bool(enabled))
        c_enabled = bool(enabled) or self._close_to_tray_enabled(hwnd)
        fn = (
            getattr(self._dll, "pn_host_set_close_interception", None)
            if self._dll is not None
            else None
        )
        if fn is not None:
            fn(self._window_host_ptr(hwnd), 1 if c_enabled else 0)

    def resolve_close(
        self, request_id: str, allow: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        decision = self.close_requests.resolve(
            hwnd, str(request_id or ""), bool(allow)
        )
        if decision is True:
            _PostMessageW(hwnd, WM_CLOSE, 1, 0)

    def focus(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        _ShowWindow(hwnd, SW_RESTORE)
        _SetForegroundWindow(hwnd)

    def quit(self) -> None:
        if self._dll is not None and self._host_ptr:
            self._dll.pn_host_post_quit(self._host_ptr)
        elif self._is_alive(self.hwnd):
            _PostMessageW(self.hwnd, WM_CLOSE, 1, 0)

    def open(
        self,
        *,
        label: str | None = None,
        title: str = "pywing",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
        x: int | None = None,
        y: int | None = None,
        min_width: int | None = None,
        min_height: int | None = None,
        max_width: int | None = None,
        max_height: int | None = None,
        resizable: bool = True,
        decorations: bool = True,
        always_on_top: bool = False,
        fullscreen: bool = False,
        theme: str = "system",
        icon: str | Path | None = None,
        content: Any = None,
    ) -> int:
        if self._on_open is None:
            raise NotSupportedError(
                "additional windows are not supported by the C++ native host"
            )
        return int(
            self._on_open(
                {
                    "label": label,
                    "title": title,
                    "width": width,
                    "height": height,
                    "url": url,
                    "debug": debug,
                    "x": x,
                    "y": y,
                    "min_width": min_width,
                    "min_height": min_height,
                    "max_width": max_width,
                    "max_height": max_height,
                    "resizable": resizable,
                    "decorations": decorations,
                    "always_on_top": always_on_top,
                    "fullscreen": fullscreen,
                    "theme": theme,
                    "icon": icon,
                    "content": content,
                }
            )
        )

    def open_window(self, **kwargs: Any) -> int:
        return self.open(**kwargs)

    def list_windows(self) -> list[dict[str, Any]]:
        alive = [h for h in list(self.window_states) if self._is_alive(h)]
        return [self.get_info(window=h) for h in alive]

    def get_info(self, *, window: WindowRef = None) -> dict[str, Any]:
        hwnd = self.resolve_window(window)
        fullscreen = bool(self._wval(hwnd, "fullscreen", self._fullscreen))
        return {
            "id": int(hwnd),
            "label": self._wval(hwnd, "label", self._label),
            "title": get_window_title(hwnd),
            "bounds": get_window_bounds(hwnd),
            "visible": bool(_IsWindowVisible(hwnd)),
            "focused": _GetForegroundWindow() == hwnd,
            "minimized": bool(_IsIconic(hwnd)),
            "maximized": bool(_IsZoomed(hwnd)) and not fullscreen,
            "fullscreen": fullscreen,
            "decorations": bool(self._wval(hwnd, "decorations", self._decorations)),
            "resizable": bool(self._wval(hwnd, "resizable", self._resizable)),
            "always_on_top": bool(self._ex_topmost(hwnd)),
            "theme": self._wval(hwnd, "theme", self._theme),
            "min_size": _size_dict(self._wval(hwnd, "min_size", self._min_size)),
            "max_size": _size_dict(self._wval(hwnd, "max_size", self._max_size)),
            "icon": self._wval(hwnd, "icon", self._icon),
        }

    @staticmethod
    def _ex_topmost(hwnd: int) -> bool:
        return bool(_ex_style(hwnd) & WS_EX_TOPMOST)

    def get_label(self, *, window: WindowRef = None) -> str:
        hwnd = self.resolve_window(window)
        return self._wval(hwnd, "label", self._label)

    def set_title(self, title: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        set_window_title(hwnd, title)

    def get_title(self, *, window: WindowRef = None) -> str:
        hwnd = self.resolve_window(window)
        return get_window_title(hwnd)

    def get_bounds(self, *, window: WindowRef = None) -> dict[str, int]:
        hwnd = self.resolve_window(window)
        return get_window_bounds(hwnd)

    def set_bounds(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window: WindowRef = None,
    ) -> None:
        hwnd = self.resolve_window(window)
        current = get_window_bounds(hwnd)
        _SetWindowPos(
            hwnd,
            None,
            current["x"] if x is None else int(x),
            current["y"] if y is None else int(y),
            current["width"] if width is None else int(width),
            current["height"] if height is None else int(height),
            SWP_NOZORDER,
        )

    def get_position(self, *, window: WindowRef = None) -> dict[str, int]:
        bounds = self.get_bounds(window=window)
        return {"x": bounds["x"], "y": bounds["y"]}

    def set_position(
        self, x: int, y: int, *, window: WindowRef = None
    ) -> None:
        self.set_bounds(x=x, y=y, window=window)

    def get_size(self, *, window: WindowRef = None) -> dict[str, int]:
        bounds = self.get_bounds(window=window)
        return {"width": bounds["width"], "height": bounds["height"]}

    def set_size(self, width: int, height: int, *, window: WindowRef = None) -> None:
        self.set_bounds(width=width, height=height, window=window)

    def center(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        area = _monitor_dict(hwnd)
        bounds = get_window_bounds(hwnd)
        self.set_bounds(
            x=area["x"] + max(0, (area["width"] - bounds["width"]) // 2),
            y=area["y"] + max(0, (area["height"] - bounds["height"]) // 2),
            window=hwnd,
        )

    def set_min_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = (max(0, int(width)), max(0, int(height)))
        if hwnd in self.window_states:
            self.window_states[hwnd]["min_size"] = value
        if hwnd == self.hwnd:
            self._min_size = value

    def set_max_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = (max(0, int(width)), max(0, int(height)))
        if hwnd in self.window_states:
            self.window_states[hwnd]["max_size"] = value
        if hwnd == self.hwnd:
            self._max_size = value

    def get_min_size(self, *, window: WindowRef = None) -> dict[str, int]:
        hwnd = self.resolve_window(window)
        return _size_dict(self._wval(hwnd, "min_size", self._min_size))

    def get_max_size(self, *, window: WindowRef = None) -> dict[str, int]:
        hwnd = self.resolve_window(window)
        return _size_dict(self._wval(hwnd, "max_size", self._max_size))

    def minimize(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        _ShowWindow(hwnd, SW_MINIMIZE)
        self._notify_background(True)

    def maximize(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False)
        _ShowWindow(hwnd, SW_MAXIMIZE)

    def restore(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False)
        _ShowWindow(hwnd, SW_RESTORE)

    def is_minimized(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(_IsIconic(hwnd))

    def is_maximized(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(_IsZoomed(hwnd)) and not self._wval(
            hwnd, "fullscreen", self._fullscreen
        )

    def set_fullscreen(
        self, fullscreen: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        want = bool(fullscreen)
        current = bool(self._wval(hwnd, "fullscreen", self._fullscreen))
        if want == current:
            return
        saved = self._wstate(hwnd).get("saved_bounds")
        if want:
            saved = get_window_bounds(hwnd)
            self.window_states.setdefault(hwnd, {})["saved_bounds"] = saved
        _SetWindowLongW(
            hwnd,
            GWL_STYLE,
            desired_window_style(True, True, want) | (_style(hwnd) & WS_VISIBLE),
        )
        if hwnd in self.window_states:
            self.window_states[hwnd]["fullscreen"] = want
        if hwnd == self.hwnd:
            self._fullscreen = want
            self._saved_bounds = saved
        if want:
            area = _monitor_dict(hwnd)
            self.set_bounds(window=hwnd, **area)
        elif saved is not None:
            self.set_bounds(window=hwnd, **saved)
        _SetWindowPos(
            hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
        )

    def is_fullscreen(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(self._wval(hwnd, "fullscreen", self._fullscreen))

    def _refresh_style(self, hwnd: int) -> None:
        _SetWindowLongW(
            hwnd,
            GWL_STYLE,
            desired_window_style(
                bool(self._wval(hwnd, "decorations", self._decorations)),
                bool(self._wval(hwnd, "resizable", self._resizable)),
                bool(self._wval(hwnd, "fullscreen", self._fullscreen)),
            )
            | (_style(hwnd) & WS_VISIBLE),
        )
        _SetWindowPos(
            hwnd,
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
        )

    def set_decorations(
        self, decorations: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        if hwnd in self.window_states:
            self.window_states[hwnd]["decorations"] = bool(decorations)
        if hwnd == self.hwnd:
            self._decorations = bool(decorations)
        self._refresh_style(hwnd)

    def has_decorations(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(self._wval(hwnd, "decorations", self._decorations))

    def set_resizable(
        self, resizable: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        if hwnd in self.window_states:
            self.window_states[hwnd]["resizable"] = bool(resizable)
        if hwnd == self.hwnd:
            self._resizable = bool(resizable)
        self._refresh_style(hwnd)

    def is_resizable(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(self._wval(hwnd, "resizable", self._resizable))

    def set_always_on_top(
        self, always_on_top: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        _SetWindowPos(
            hwnd,
            HWND_TOPMOST if always_on_top else HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE,
        )

    def is_always_on_top(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return self._ex_topmost(hwnd)

    def set_theme(self, theme: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        value = normalize_theme(theme)
        if hwnd in self.window_states:
            self.window_states[hwnd]["theme"] = value
        if hwnd == self.hwnd:
            self._theme = value

    def get_theme(self, *, window: WindowRef = None) -> str:
        hwnd = self.resolve_window(window)
        return self._wval(hwnd, "theme", self._theme)

    def set_icon(
        self, icon: str | Path | None, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = None if icon is None else str(icon)
        if hwnd in self.window_states:
            self.window_states[hwnd]["icon"] = value
        if hwnd == self.hwnd:
            self._icon = value
        load_path = value
        if load_path is None:
            from pywing.platforms.win.win32_window import default_window_icon

            default_icon = default_window_icon()
            if default_icon.is_file():
                load_path = str(default_icon)
        if not load_path or _LoadImageW is None:
            return
        path = Path(load_path).expanduser()
        if not path.is_absolute() and not path.exists():
            base_dir = getattr(self._app, "base_dir", None)
            if base_dir is not None:
                candidate = Path(base_dir) / path
                if candidate.exists():
                    path = candidate
        if not path.is_file():
            return
        path_str = str(path.resolve())
        small_w = int(_GetSystemMetrics(SM_CXSMICON)) or 16
        small_h = int(_GetSystemMetrics(SM_CYSMICON)) or 16
        big_w = int(_GetSystemMetrics(SM_CXICON)) or 32
        big_h = int(_GetSystemMetrics(SM_CYICON)) or 32
        hicon_small = int(
            _LoadImageW(None, path_str, IMAGE_ICON, small_w, small_h, LR_LOADFROMFILE)
            or 0
        )
        hicon_big = int(
            _LoadImageW(None, path_str, IMAGE_ICON, big_w, big_h, LR_LOADFROMFILE)
            or 0
        )
        for hicon in (hicon_small, hicon_big):
            if hicon:
                self._icon_handles.append(hicon)
        if hicon_small:
            _SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
        if hicon_big:
            _SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)

    def set_material(
        self, material: str | None, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        normalized = "none" if material is None else str(material).strip().lower()
        if normalized in ("", "off"):
            normalized = "none"
        if normalized not in ("none", "glass", "glass-clear", "vibrancy"):
            raise ValueError(f"unsupported window material: {material!r}")
        value = None if normalized == "none" else normalized
        if hwnd in self.window_states:
            self.window_states[hwnd]["material"] = value
        self._material = value
        if sys.platform == "win32":
            lib = self._dll
            fn = (
                getattr(lib, "pn_host_window_set_material", None)
                if lib is not None
                else None
            )
            host_ptr = self._window_host_ptr(hwnd)
            if fn is not None and host_ptr:
                try:
                    fn.argtypes = [c.c_void_p, c.c_char_p]
                    fn.restype = c.c_int32
                except (AttributeError, TypeError):
                    pass
                status = int(fn(host_ptr, normalized.encode("utf-8")) or 0)
                if status < 0:
                    _logger.debug(
                        "pn_host_window_set_material failed: status %s", status
                    )

    def is_focused(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return _GetForegroundWindow() == hwnd

    def is_visible(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        return bool(_IsWindowVisible(hwnd))

    def current_monitor(self, *, window: WindowRef = None) -> dict[str, Any] | None:
        hwnd = self.resolve_window(window)
        return _monitor_dict(hwnd)

    def primary_monitor(self) -> dict[str, Any] | None:
        return _monitor_dict(None)

    def available_monitors(self) -> list[dict[str, Any]]:
        return [_monitor_dict(None)]

    def _webview_for(self, hwnd: int) -> Any:
        wv = self._wstate(hwnd).get("webview")
        if wv is not None:
            return wv
        return self._webview if hwnd == self.hwnd else None

    def execute_js(self, script: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is not None:
            wv.execute_script(str(script))
            return
        raise NotSupportedError("execute_js is only supported for WebView windows")

    def document_uri(self, *, window: WindowRef = None) -> str:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is not None:
            return str(wv.document_uri())
        raise NotSupportedError("document_uri is only supported for WebView windows")

    def navigate(self, url: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is None:
            raise NotSupportedError("navigate is only supported for WebView windows")
        wv.navigate(str(url))

    def reload(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is None:
            raise NotSupportedError("reload is only supported for WebView windows")
        wv.reload()

    def set_zoom(self, zoom: float, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is None:
            raise NotSupportedError("set_zoom is only supported for WebView windows")
        wv.set_zoom(float(zoom))

    def show_devtools(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is None:
            raise NotSupportedError(
                "show_devtools is only supported for WebView windows"
            )
        wv.show_devtools()

    def screenshot(
        self, path: str | Path, *, window: WindowRef = None
    ) -> str:
        hwnd = self.resolve_window(window)
        wv = self._webview_for(hwnd)
        if wv is not None:
            return str(
                wv.capture_preview(str(path), wait_timeout=15.0)
            )
        context = self._wstate(hwnd).get("context") or self._context
        if context is None:
            raise NotSupportedError("native context is unavailable")
        context.capture_png(str(path))
        return str(path)
