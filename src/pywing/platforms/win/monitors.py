"""Win32 monitor enumeration for the window monitor API.

Returns platform-neutral monitor dictionaries shaped like Tauri's ``Monitor``:

    {"name", "position", "size", "work_area", "scale_factor"}

Coordinates are physical screen pixels in the same top-left origin space as
the rest of the Windows window API.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Any

user32 = ctypes.windll.user32
shcore = ctypes.windll.shcore

MONITOR_DEFAULTTONEAREST = 2
MONITOR_DEFAULTTOPRIMARY = 1
MONITORINFOF_PRIMARY = 0x1
MDT_EFFECTIVE_DPI = 0

_MAX_PATH = 32


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * _MAX_PATH),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HMONITOR,
    wintypes.HDC,
    ctypes.POINTER(_RECT),
    wintypes.LPARAM,
)

user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [_POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.EnumDisplayMonitors.argtypes = [
    wintypes.HDC,
    ctypes.c_void_p,
    MONITORENUMPROC,
    wintypes.LPARAM,
]
user32.EnumDisplayMonitors.restype = wintypes.BOOL

try:
    shcore.GetDpiForMonitor.argtypes = [
        wintypes.HMONITOR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.UINT),
        ctypes.POINTER(wintypes.UINT),
    ]
    shcore.GetDpiForMonitor.restype = ctypes.c_long
except AttributeError:  # pre-Windows 8.1, or a stripped shcore
    shcore = None


def _rect_parts(rect: _RECT) -> tuple[dict[str, int], dict[str, int]]:
    return (
        {"x": int(rect.left), "y": int(rect.top)},
        {"width": int(rect.right - rect.left), "height": int(rect.bottom - rect.top)},
    )


def _scale_factor(hmon: wintypes.HMONITOR) -> float:
    if shcore is None:
        return 1.0
    dpi_x = wintypes.UINT()
    dpi_y = wintypes.UINT()
    try:
        hr = shcore.GetDpiForMonitor(
            hmon, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
    except Exception:  # noqa: BLE001 — DPI is informational; never fail the call
        return 1.0
    if hr == 0 and dpi_x.value:
        return float(dpi_x.value) / 96.0
    return 1.0


def _monitor_dict(hmon: wintypes.HMONITOR) -> dict[str, Any] | None:
    info = _MONITORINFOEXW()
    info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
    if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        return None
    position, size = _rect_parts(info.rcMonitor)
    work_position, work_size = _rect_parts(info.rcWork)
    name = str(info.szDevice) or None
    return {
        "name": name,
        "position": position,
        "size": size,
        "work_area": {"position": work_position, "size": work_size},
        "scale_factor": _scale_factor(hmon),
    }


def current_monitor(hwnd: int) -> dict[str, Any] | None:
    """Monitor containing (or nearest to) the window, or None."""
    hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
    if not hmon:
        return None
    return _monitor_dict(hmon)


def primary_monitor() -> dict[str, Any] | None:
    """The primary display."""
    hmon = user32.MonitorFromPoint(_POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
    if not hmon:
        return None
    return _monitor_dict(hmon)


def available_monitors() -> list[dict[str, Any]]:
    """All connected displays."""
    monitors: list[dict[str, Any]] = []

    def _collect(hmon, _hdc, _rect, _data) -> bool:
        item = _monitor_dict(hmon)
        if item is not None:
            monitors.append(item)
        return True

    callback = MONITORENUMPROC(_collect)
    user32.EnumDisplayMonitors(None, None, callback, 0)
    return monitors
