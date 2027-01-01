"""Platform helpers for native UI integration tests (Windows and macOS)."""

from __future__ import annotations

import ctypes
import importlib.util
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

NATIVE_UI_AVAILABLE = (
    sys.platform == "win32"
    or (
        sys.platform == "darwin"
        and importlib.util.find_spec("AppKit") is not None
        and importlib.util.find_spec("objc") is not None
    )
) and NATIVE_LIB_PATH.is_file()

_SHARED_DLL = None


def native_ui_library():
    global _SHARED_DLL
    if _SHARED_DLL is None:
        if sys.platform == "win32":
            from pywing.platforms.win.native import load_native_dll

            _SHARED_DLL = load_native_dll()
        else:
            _SHARED_DLL = ctypes.CDLL(str(NATIVE_LIB_PATH))
    return _SHARED_DLL


@contextmanager
def native_window_context(
    width: int, height: int
) -> Iterator[tuple[NativeUiContext, object]]:
    if sys.platform == "win32":
        from pywing.platforms.win.win32_window import (
            create_main_window,
            destroy_window,
        )

        window = create_main_window(
            title="native UI integration test",
            width=width,
            height=height,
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


@contextmanager
def native_host_runtime(
    width: int = 640,
    height: int = 420,
    title: str = "pywing C++ host test",
) -> Iterator[tuple[object, object, int, int]]:
    """Run a real ``PnHost`` window + message loop on a dedicated UI thread."""
    import threading

    from pywing.host.context import HostUiContext, load_host_library

    dll = load_host_library()
    ready = threading.Event()
    box: list[int] = []

    def ui_main() -> None:
        host_ptr = int(
            dll.pn_host_create_window(title.encode("utf-8"), width, height, 0.0)
            or 0
        )
        box.append(host_ptr)
        ready.set()
        if host_ptr:
            dll.pn_host_run_loop(host_ptr)
            dll.pn_host_destroy(host_ptr)
            dll.pn_host_free(host_ptr)

    thread = threading.Thread(target=ui_main, name="test-pn-host-ui", daemon=True)
    thread.start()
    if not ready.wait(15) or not box or not box[0]:
        raise RuntimeError("failed to create C++ PnHost test window")
    host_ptr = box[0]
    hwnd = int(dll.pn_host_hwnd(host_ptr) or 0)
    try:
        context = HostUiContext(dll, host_ptr)
        yield context, dll, host_ptr, hwnd
    finally:
        dll.pn_host_post_quit(host_ptr)
        thread.join(timeout=15)
        if thread.is_alive():
            raise RuntimeError("C++ PnHost test UI thread did not exit")


def send_host_message(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> int:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    fn = user32.SendMessageW
    fn.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_size_t,
        ctypes.c_ssize_t,
    ]
    fn.restype = ctypes.c_ssize_t
    return int(fn(hwnd, msg, wparam, lparam))
