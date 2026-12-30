"""Windows monitor enumeration tests (real Win32 calls, no window created)."""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def _assert_monitor_shape(monitor: dict) -> None:
    assert set(monitor) == {"name", "position", "size", "work_area", "scale_factor"}
    assert monitor["name"] is None or isinstance(monitor["name"], str)
    assert set(monitor["position"]) == {"x", "y"}
    assert set(monitor["size"]) == {"width", "height"}
    assert monitor["size"]["width"] > 0 and monitor["size"]["height"] > 0
    work_area = monitor["work_area"]
    assert set(work_area) == {"position", "size"}
    assert set(work_area["size"]) == {"width", "height"}
    assert work_area["size"]["width"] <= monitor["size"]["width"]
    assert work_area["size"]["height"] <= monitor["size"]["height"]
    assert isinstance(monitor["scale_factor"], float)
    assert monitor["scale_factor"] > 0


def test_available_monitors_and_primary() -> None:
    from pywing.platforms.win import monitors

    available = monitors.available_monitors()
    for monitor in available:
        _assert_monitor_shape(monitor)

    primary = monitors.primary_monitor()
    if available:
        assert primary is not None
        _assert_monitor_shape(primary)
        assert primary in available


def test_current_monitor_for_window() -> None:
    import ctypes

    from pywing.platforms.win import monitors

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetDesktopWindow.restype = ctypes.c_void_p
    monitor = monitors.current_monitor(int(user32.GetDesktopWindow() or 0))
    if monitors.available_monitors():
        assert monitor is not None
        _assert_monitor_shape(monitor)
        assert monitor in monitors.available_monitors()
    else:
        assert monitor is None
