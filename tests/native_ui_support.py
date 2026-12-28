"""Platform helpers for native UI integration tests (Windows and macOS)."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pywing
from pywing.ui.native import NativeUi, NativeUiContext

if sys.platform == "win32":
    NATIVE_LIB_PATH = (
        Path(pywing.__file__).resolve().parent
        / "platforms"
        / "win"
        / "bin"
        / "pywing_native.dll"
    )
elif sys.platform == "darwin":
    NATIVE_LIB_PATH = (
        Path(pywing.__file__).resolve().parent
        / "platforms"
        / "mac"
        / "bin"
        / "pywing_native.dylib"
    )
else:
    NATIVE_LIB_PATH = Path("/nonexistent/pywing-native-ui")

NATIVE_UI_AVAILABLE = sys.platform in ("win32", "darwin") and NATIVE_LIB_PATH.is_file()

_SHARED_DLL = None


def native_ui_library():
    global _SHARED_DLL
    if _SHARED_DLL is None:
        if sys.platform == "win32":
            from pywing.platforms.win.native import Native

            _SHARED_DLL = Native().dll
        else:
            _SHARED_DLL = ctypes.CDLL(str(NATIVE_LIB_PATH))
    return _SHARED_DLL


@contextmanager
def native_window_context(
    width: int, height: int
) -> Iterator[tuple[NativeUiContext, object]]:
    if sys.platform == "win32":
        import win32gui

        from pywing.platforms.win.win32_window import (
            create_main_window,
            destroy_window,
        )

        window = create_main_window(
            title="native UI integration test",
            width=width,
            height=height,
            wndproc=lambda hwnd, msg, wparam, lparam: win32gui.DefWindowProc(
                hwnd, msg, wparam, lparam
            ),
        )
        context = NativeUi(native_ui_library()).create(window.hwnd, width, height, 1.0)
        try:
            yield context, window.hwnd
        finally:
            context.destroy()
            destroy_window(window.hwnd)
        return

    if sys.platform == "darwin":
        import objc
        from AppKit import NSApplication, NSBackingStoreBuffered, NSWindow
        from Foundation import NSMakeRect

        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(1)
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(100, 100, width, height), 15, NSBackingStoreBuffered, False
        )
        window.setReleasedWhenClosed_(False)
        scale = float(window.backingScaleFactor() or 1.0)
        context = NativeUi(native_ui_library()).create(
            objc.pyobjc_id(window),
            max(1, int(round(width * scale))),
            max(1, int(round(height * scale))),
            scale,
        )
        try:
            yield context, window
        finally:
            context.destroy()
            window.close()
        return

    raise RuntimeError(f"native UI not supported on {sys.platform}")
