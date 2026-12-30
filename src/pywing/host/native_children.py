"""Shared lifecycle manager for NativeView secondary windows in C++ host sessions."""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from typing import Any

from pywing.automation_driver import (
    register_automation_driver,
    unregister_automation_driver,
)
from pywing.host.backend import HostNativeBackend
from pywing.host.context import PN_HOST_WINDOW_FORCE_CLOSE
from pywing.host.window_ops import (
    WM_CLOSE,
    HostWindowController,
    _IsWindow,
    _PostMessageW,
)
from pywing.ipc import cancel_window_for_app
from pywing.platforms.capabilities import NotSupportedError
from pywing.ui.automation import NativeAutomationDriver
from pywing.ui.native import NativeUiError
from pywing.ui.view import NativeView
from pywing.window import normalize_theme

logger = logging.getLogger("pywing.host.native_children")


class NativeChildManager:
    """Owns Python backends and automation drivers for native child windows.

    C++ owns each child ``PnHost`` and its ``PnUiContext`` (freed on ``WM_NCDESTROY``).
    All methods run on the session worker thread.
    """

    def __init__(
        self,
        *,
        dll: Any,
        app: Any = None,
        parent_host_ptr: int = 0,
        label_factory: Callable[[], str] | None = None,
    ) -> None:
        self.dll = dll
        self.app = app
        self.parent_host_ptr = int(parent_host_ptr or 0)
        self.label_factory = label_factory
        self.backends: dict[int, HostNativeBackend] = {}
        self.child_hosts: dict[int, int] = {}
        self.drivers: dict[int, NativeAutomationDriver] = {}
        self._label_seq = 0
        self._controller: HostWindowController | None = None

    def owns(self, hwnd: int) -> bool:
        return hwnd in self.backends or hwnd in self.child_hosts

    def _is_alive(self, hwnd: int, dll: Any = None) -> bool:
        if sys.platform == "darwin":
            lib = dll if dll is not None else self.dll
            fn = getattr(lib, "pn_host_window_is_alive", None)
            if fn is not None:
                try:
                    return bool(fn(int(hwnd)))
                except Exception:  # noqa: BLE001
                    return False
        return bool(_IsWindow(hwnd))

    def _close_window(self, hwnd: int, dll: Any = None) -> None:
        hwnd = int(hwnd)
        if sys.platform == "darwin":
            lib = dll if dll is not None else self.dll
            host_ptr = int(self.child_hosts.get(hwnd, 0) or 0)
            fn = getattr(lib, "pn_host_window_action", None)
            if fn is not None and host_ptr:
                fn(int(host_ptr), PN_HOST_WINDOW_FORCE_CLOSE, 1)
                return
        _PostMessageW(hwnd, WM_CLOSE, 1, 0)

    def has_live(self) -> bool:
        return any(self._is_alive(hwnd) for hwnd in list(self.backends))

    def _next_label(self, controller: HostWindowController) -> str:
        if self.label_factory is not None:
            return str(self.label_factory())
        labels = {st.get("label") for st in controller.window_states.values()}
        while True:
            self._label_seq += 1
            candidate = f"native-window-{self._label_seq}"
            if candidate not in labels:
                return candidate

    def _resolve_parent_host_ptr(
        self, controller: HostWindowController, preferred: int, dll: Any
    ) -> int:
        candidates: list[tuple[int, int]] = []
        primary_hwnd = int(controller.hwnd or 0)
        primary_ptr = int(controller._host_ptr or self.parent_host_ptr or preferred or 0)
        candidates.append((primary_hwnd, primary_ptr))
        if preferred and preferred != primary_ptr:
            for hwnd, st in list(controller.window_states.items()):
                if int(st.get("host_ptr") or 0) == preferred:
                    candidates.insert(0, (int(hwnd), preferred))
                    break
        for hwnd, st in list(controller.window_states.items()):
            pair = (int(hwnd), int(st.get("host_ptr") or 0))
            if pair not in candidates:
                candidates.append(pair)
        for hwnd, host_ptr in candidates:
            if not host_ptr or not self._is_alive(hwnd, dll=dll):
                continue
            if not dll.pn_host_should_quit(host_ptr):
                return host_ptr
        raise NativeUiError("no live parent window available for native child")

    def open_native(
        self,
        parent_host_ptr: int,
        kwargs: dict[str, Any],
        content: Any,
        controller: HostWindowController,
        session_post: Callable[[Callable[[], Any]], Any],
        dll: Any = None,
    ) -> int:
        if not isinstance(content, NativeView):
            raise NotSupportedError(
                "secondary NativeView window requires content to be a NativeView"
            )
        dll = dll if dll is not None else self.dll
        self._controller = controller
        self.parent_host_ptr = int(parent_host_ptr or self.parent_host_ptr)
        parent_ptr = self._resolve_parent_host_ptr(controller, int(parent_host_ptr or 0), dll)

        label = str(kwargs.get("label") or self._next_label(controller))
        title = str(kwargs.get("title") or "pywing")
        width = max(1, int(kwargs.get("width") or 720))
        height = max(1, int(kwargs.get("height") or 480))

        child_host_ptr = int(
            dll.pn_host_create_child_window(
                parent_ptr, title.encode("utf-8"), width, height
            )
            or 0
        )
        if not child_host_ptr:
            raise NativeUiError("pn_host_create_child_window failed")
        child_hwnd = int(dll.pn_host_hwnd(child_host_ptr) or 0)
        if not child_hwnd:
            raise NativeUiError("child host window handle is missing")

        min_w, min_h = kwargs.get("min_width"), kwargs.get("min_height")
        max_w, max_h = kwargs.get("max_width"), kwargs.get("max_height")
        icon = kwargs.get("icon")
        st: dict[str, Any] = {
            "label": label,
            "host_ptr": child_host_ptr,
            "webview": None,
            "min_size": (
                (max(0, int(min_w or 0)), max(0, int(min_h or 0)))
                if (min_w is not None or min_h is not None)
                else None
            ),
            "max_size": (
                (max(0, int(max_w or 0)), max(0, int(max_h or 0)))
                if (max_w is not None or max_h is not None)
                else None
            ),
            "theme": normalize_theme(kwargs.get("theme") or "system"),
            "icon": str(icon) if icon is not None else None,
            "fullscreen": False,
            "decorations": bool(kwargs.get("decorations", True)),
            "resizable": bool(kwargs.get("resizable", True)),
            "saved_bounds": None,
        }
        controller.window_states[child_hwnd] = st
        self.child_hosts[child_hwnd] = child_host_ptr
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import register_window_handle

            register_window_handle(child_hwnd, child_host_ptr, dll)

        try:
            backend = HostNativeBackend(
                child_hwnd,
                content,
                host_ptr=child_host_ptr,
                post=session_post,
                dll=dll,
            )
            self.backends[child_hwnd] = backend
            st["context"] = backend.context
            driver = NativeAutomationDriver(backend, session_post)
            register_automation_driver(child_hwnd, driver)
            self.drivers[child_hwnd] = driver
            backend.automation_driver = driver
        except Exception:
            self._close_window(child_hwnd, dll=dll)
            self.close_cleanup(child_hwnd)
            raise

        try:
            controller.set_decorations(st["decorations"], window=child_hwnd)
            controller.set_resizable(st["resizable"], window=child_hwnd)
            if kwargs.get("always_on_top"):
                controller.set_always_on_top(True, window=child_hwnd)
            if kwargs.get("fullscreen"):
                controller.set_fullscreen(True, window=child_hwnd)
            if kwargs.get("x") is not None or kwargs.get("y") is not None:
                controller.set_bounds(
                    x=kwargs.get("x"), y=kwargs.get("y"), window=child_hwnd
                )
            if st["icon"]:
                controller.set_icon(st["icon"], window=child_hwnd)
            if sys.platform == "darwin":
                if st["min_size"] is not None:
                    controller.set_min_size(
                        *st["min_size"], window=child_hwnd
                    )
                if st["max_size"] is not None:
                    controller.set_max_size(
                        *st["max_size"], window=child_hwnd
                    )
                controller.set_theme(st["theme"], window=child_hwnd)
        except Exception:  # noqa: BLE001
            logger.debug("failed to apply native child window options", exc_info=True)

        if self.app is not None and getattr(self.app, "plugins", None) is not None:
            try:
                self.app.plugins.window_ready(child_hwnd)
            except Exception:  # noqa: BLE001
                logger.debug("window_ready hook failed for native child", exc_info=True)
        return child_hwnd

    def pump(self) -> int:
        worked = 0
        for hwnd in list(self.backends):
            if hwnd not in self.backends:
                continue
            if not self._is_alive(hwnd):
                self.close_cleanup(hwnd)
                continue
            backend = self.backends[hwnd]
            try:
                worked += int(backend.drain_events() or 0)
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, NativeUiError) or not self._is_alive(hwnd):
                    self.close_cleanup(hwnd)
                else:
                    logger.debug("native child event drain failed", exc_info=True)
        for hwnd in list(self.child_hosts):
            if hwnd not in self.backends and not self._is_alive(hwnd):
                self.close_cleanup(hwnd)
        return worked

    def close_cleanup(self, hwnd: int) -> None:
        hwnd = int(hwnd)
        if not self.owns(hwnd):
            return
        backend = self.backends.pop(hwnd, None)
        driver = self.drivers.pop(hwnd, None)
        self.child_hosts.pop(hwnd, None)
        if driver is not None:
            try:
                unregister_automation_driver(hwnd, driver)
            except Exception:  # noqa: BLE001
                pass
        if backend is not None:
            try:
                backend.destroy()
            except Exception:  # noqa: BLE001
                logger.debug("native child backend destroy failed", exc_info=True)
            if backend.context is not None:
                try:
                    backend.context.destroy()
                except Exception:  # noqa: BLE001
                    pass
        controller = self._controller
        if controller is not None:
            controller.close_requests.clear(hwnd)
            controller.window_states.pop(hwnd, None)
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import unregister_window_handle

            unregister_window_handle(hwnd)
        if self.app is not None:
            try:
                cancel_window_for_app(self.app, hwnd)
            except Exception:  # noqa: BLE001
                pass

    def close_all(self) -> None:
        hwnds = list(dict.fromkeys([*self.backends, *self.child_hosts]))
        for hwnd in hwnds:
            if self._is_alive(hwnd):
                self._close_window(hwnd)
            self.close_cleanup(hwnd)
