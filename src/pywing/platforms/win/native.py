"""ctypes bindings for pywing_native.dll — WebView2 without the CLR.

The shim owns WebView2 COM objects. Window, menu, tray and message pump are
owned by the C++ PnHost host; Python hosts call it via ``pn_host_*``.
"""

from __future__ import annotations

import ctypes
import os
from collections.abc import Callable
from pathlib import Path

BIN_DIR = Path(__file__).resolve().parent / "bin"
DLL_PATH = BIN_DIR / "pywing_native.dll"

MESSAGE_HANDLER = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p
)
SIMPLE_HANDLER = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
RESOURCE_HANDLER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)
ALLOW_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
URI_HANDLER = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_char_p)


class NativeError(RuntimeError):
    """Raised when the shim is missing or a COM call returns an error."""


class Native:
    """Thin typed wrapper; keeps Python callbacks alive per WebView."""

    def __init__(self) -> None:
        if not DLL_PATH.is_file():
            raise NativeError(
                f"Native shim not found: {DLL_PATH}\n"
                "Build it with scripts/build_native.bat (MSVC + WebView2 SDK)."
            )
        os.add_dll_directory(str(BIN_DIR))
        try:
            self.dll = ctypes.CDLL(str(DLL_PATH))
        except OSError as exc:
            raise NativeError(
                f"Failed to load native shim: {DLL_PATH}\n"
                "Confirm WebView2Loader.dll is beside the shim.\n"
                f"Details: {exc}"
            ) from exc
        self._declare()
        # view handle -> callback objects, so the GC cannot free them
        self._callbacks: dict[int, list[object]] = {}

    def _declare(self) -> None:
        d = self.dll
        c = ctypes
        d.pn_env_create.argtypes = [
            c.c_wchar_p,
            c.c_wchar_p,
            c.POINTER(c.c_wchar_p),
            c.c_int,
        ]
        d.pn_env_create.restype = c.c_long
        self._pn_env_destroy = getattr(d, "pn_env_destroy", None)
        if self._pn_env_destroy is not None:
            self._pn_env_destroy.argtypes = []
            self._pn_env_destroy.restype = None
        self._pn_background_mode = getattr(d, "pn_set_background_mode", None)
        if self._pn_background_mode is not None:
            self._pn_background_mode.argtypes = [c.c_void_p, c.c_int]
            self._pn_background_mode.restype = c.c_long
        d.pn_webview_create.argtypes = [c.c_void_p, c.POINTER(c.c_void_p)]
        d.pn_webview_create.restype = c.c_long
        d.pn_settings.argtypes = [c.c_void_p, c.c_int, c.c_int]
        d.pn_settings.restype = c.c_long
        # Optional export: absent in shims built before accelerator control was
        # added, so source updates with an older DLL do not fail startup.
        self._pn_browser_accelerator_keys = getattr(
            d, "pn_set_browser_accelerator_keys", None
        )
        if self._pn_browser_accelerator_keys is not None:
            self._pn_browser_accelerator_keys.argtypes = [c.c_void_p, c.c_int]
            self._pn_browser_accelerator_keys.restype = c.c_long
        self._pn_capture_preview = getattr(d, "pn_capture_preview", None)
        if self._pn_capture_preview is not None:
            self._pn_capture_preview.argtypes = [c.c_void_p, c.c_wchar_p]
            self._pn_capture_preview.restype = c.c_long
        d.pn_on_web_message.argtypes = [c.c_void_p, MESSAGE_HANDLER, c.c_void_p]
        d.pn_on_navigation_starting.argtypes = [c.c_void_p, ALLOW_HANDLER, c.c_void_p]
        d.pn_on_new_window.argtypes = [c.c_void_p, URI_HANDLER, c.c_void_p]
        d.pn_document_uri.argtypes = [c.c_void_p]
        d.pn_document_uri.restype = c.c_wchar_p
        d.pn_on_navigation_completed.argtypes = [c.c_void_p, SIMPLE_HANDLER]
        d.pn_on_resource_requested.argtypes = [c.c_void_p, RESOURCE_HANDLER]
        d.pn_add_resource_filter.argtypes = [c.c_void_p, c.c_wchar_p]
        d.pn_add_resource_filter.restype = c.c_long
        d.pn_resource_uri.argtypes = [c.c_void_p]
        d.pn_resource_uri.restype = c.c_wchar_p
        for name in ("pn_respond_file",):
            fn = getattr(d, name)
            fn.argtypes = [c.c_void_p, c.c_wchar_p, c.c_int, c.c_wchar_p]
            fn.restype = c.c_long
        d.pn_respond_status.argtypes = [c.c_void_p, c.c_int, c.c_wchar_p]
        d.pn_respond_status.restype = c.c_long
        for name in ("pn_add_init_script", "pn_execute_script", "pn_navigate"):
            fn = getattr(d, name)
            fn.argtypes = [c.c_void_p, c.c_wchar_p]
            fn.restype = c.c_long
        d.pn_reload.argtypes = [c.c_void_p]
        d.pn_reload.restype = c.c_long
        d.pn_post_message.argtypes = [c.c_void_p, c.c_wchar_p]
        d.pn_post_message.restype = c.c_long
        d.pn_set_bounds.argtypes = [c.c_void_p, c.c_int, c.c_int]
        d.pn_set_bounds.restype = c.c_long
        d.pn_set_visible.argtypes = [c.c_void_p, c.c_int]
        d.pn_set_visible.restype = c.c_long
        d.pn_set_background.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int]
        d.pn_set_background.restype = c.c_long
        d.pn_destroy.argtypes = [c.c_void_p]
        d.pn_destroy.restype = None

    @staticmethod
    def _check(hr: int, what: str) -> None:
        if hr < 0:
            raise NativeError(f"{what} failed (HRESULT 0x{hr & 0xFFFFFFFF:08X})")

    def create_environment(
        self, user_data: Path, scheme: str, origins: list[str]
    ) -> None:
        array = (ctypes.c_wchar_p * len(origins))(*origins)
        hr = self.dll.pn_env_create(str(user_data), scheme, array, len(origins))
        self._check(hr, "WebView2 environment creation")

    def destroy_environment(self) -> bool:
        if self._pn_env_destroy is None:
            return False
        self._pn_env_destroy()
        return True

    def create_webview(self, hwnd: int) -> int:
        view = ctypes.c_void_p()
        hr = self.dll.pn_webview_create(ctypes.c_void_p(hwnd), ctypes.byref(view))
        self._check(hr, "WebView2 controller creation")
        return int(view.value or 0)

    def settings(self, view: int, *, devtools: bool, context_menus: bool) -> None:
        self._check(
            self.dll.pn_settings(view, int(devtools), int(context_menus)),
            "WebView2 settings",
        )

    def set_browser_accelerator_keys(self, view: int, enabled: bool) -> bool:
        """Enable/disable browser accelerators; False when the shim lacks it."""
        if self._pn_browser_accelerator_keys is None:
            return False
        self._check(
            self._pn_browser_accelerator_keys(view, int(enabled)),
            "browser accelerator key setting",
        )
        return True

    def on_web_message(
        self, view: int, handler: Callable[[str, str], None]
    ) -> None:
        def _relay(_user: int, raw: bytes, source: bytes) -> None:
            handler(
                raw.decode("utf-8") if raw else "",
                source.decode("utf-8") if source else "",
            )

        callback = MESSAGE_HANDLER(_relay)
        self._callbacks.setdefault(view, []).append(callback)
        self.dll.pn_on_web_message(view, callback, None)

    def on_navigation_starting(
        self, view: int, handler: Callable[[str], bool]
    ) -> None:
        def _relay(_user: int, uri: bytes) -> int:
            return 1 if handler(uri.decode("utf-8") if uri else "") else 0

        callback = ALLOW_HANDLER(_relay)
        self._callbacks.setdefault(view, []).append(callback)
        self.dll.pn_on_navigation_starting(view, callback, None)

    def on_new_window(self, view: int, handler: Callable[[str], None]) -> None:
        def _relay(_user: int, uri: bytes) -> None:
            handler(uri.decode("utf-8") if uri else "")

        callback = URI_HANDLER(_relay)
        self._callbacks.setdefault(view, []).append(callback)
        self.dll.pn_on_new_window(view, callback, None)

    def document_uri(self, view: int) -> str:
        return self.dll.pn_document_uri(view) or ""

    def on_navigation_completed(self, view: int, handler: Callable[[], None]) -> None:
        callback = SIMPLE_HANDLER(lambda _user: handler())
        self._callbacks.setdefault(view, []).append(callback)
        self.dll.pn_on_navigation_completed(view, callback)

    def on_resource_requested(self, view: int, handler: Callable[[int], None]) -> None:
        callback = RESOURCE_HANDLER(lambda _user, args: handler(int(args or 0)))
        self._callbacks.setdefault(view, []).append(callback)
        self.dll.pn_on_resource_requested(view, callback)

    def add_resource_filter(self, view: int, uri_filter: str) -> None:
        self._check(self.dll.pn_add_resource_filter(view, uri_filter), "resource filter")

    def resource_uri(self, args: int) -> str:
        return self.dll.pn_resource_uri(args) or ""

    def respond_file(self, args: int, path: Path, status: int, headers: str) -> None:
        self._check(
            self.dll.pn_respond_file(args, str(path), status, headers),
            f"resource response for {path}",
        )

    def respond_status(self, args: int, status: int, reason: str) -> None:
        self._check(self.dll.pn_respond_status(args, status, reason), "resource response")

    def add_init_script(self, view: int, js: str) -> None:
        self._check(self.dll.pn_add_init_script(view, js), "init script")

    def execute_script(self, view: int, js: str) -> None:
        self._check(self.dll.pn_execute_script(view, js), "ExecuteScript")

    def capture_preview(self, view: int, path: str | Path) -> None:
        if self._pn_capture_preview is None:
            raise NativeError(
                "pywing_native.dll is missing pn_capture_preview; "
                "rebuild it with scripts/build_native.bat"
            )
        self._check(
            self._pn_capture_preview(view, str(path)), "CapturePreview"
        )

    def navigate(self, view: int, url: str) -> None:
        self._check(self.dll.pn_navigate(view, url), f"navigation to {url}")

    def reload(self, view: int) -> None:
        self._check(self.dll.pn_reload(view), "reload")

    def post_message(self, view: int, json_text: str) -> None:
        self._check(self.dll.pn_post_message(view, json_text), "PostWebMessageAsJson")

    def set_bounds(self, view: int, width: int, height: int) -> None:
        self._check(self.dll.pn_set_bounds(view, width, height), "bounds")

    def set_visible(self, view: int, visible: bool) -> None:
        self._check(self.dll.pn_set_visible(view, int(visible)), "visibility")

    def set_background_mode(self, view: int, background: bool) -> bool:
        if self._pn_background_mode is None:
            self.set_visible(view, not background)
            return False
        self._check(
            self._pn_background_mode(view, int(background)),
            "WebView2 background mode",
        )
        return True

    def set_background(self, view: int, rgb: tuple[int, int, int]) -> None:
        r, g, b = rgb
        self._check(self.dll.pn_set_background(view, r, g, b), "background color")

    def destroy(self, view: int) -> None:
        self.dll.pn_destroy(view)
        self._callbacks.pop(view, None)
