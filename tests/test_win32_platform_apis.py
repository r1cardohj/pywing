"""Windows platform helpers and host runtime do not require pywin32."""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_win32_window_helpers_and_host_modules_are_pywin32_free() -> None:
    code = (
        "import sys, ctypes; "
        "from pywing.platforms.win.win32_window import create_main_window, "
        "get_client_size, desired_style, destroy_window; "
        "w = create_main_window(title='ctypes-check', width=320, height=200); "
        "assert get_client_size(w.hwnd)[0] > 0; "
        "destroy_window(w.hwnd); "
        "import pywing.host.app_runner, pywing.host.webview_runner, "
        "pywing.host.webview_backend, pywing.host.services, pywing.host.menus; "
        "bad = [m for m in sys.modules if m in {'win32gui', 'win32api', 'win32con', "
        "'win32clipboard', 'pythoncom'}]; "
        "assert not bad, bad"
    )
    import subprocess

    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)


def test_desired_style_and_ctypes_user32_symbols_exist() -> None:
    import ctypes

    from pywing.platforms.win.win32_window import desired_style

    assert desired_style(True, True) & 0x00040000
    assert not (desired_style(True, False) & 0x00040000)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    for name in (
        "CreateWindowExW",
        "DestroyWindow",
        "GetWindowRect",
        "SetWindowPos",
        "DefWindowProcW",
        "AppendMenuW",
        "RegisterHotKey",
    ):
        assert getattr(user32, name)


def test_default_window_icon_is_valid_ico() -> None:
    from pywing.fastbuild.winapp import default_windows_icon
    from pywing.platforms.win.win32_window import (
        default_window_icon,
        destroy_icon,
        load_window_icon,
    )

    icon = default_window_icon()
    assert icon.is_file()
    assert icon == default_windows_icon()
    hicon = load_window_icon(icon)
    assert hicon
    destroy_icon(hicon)
