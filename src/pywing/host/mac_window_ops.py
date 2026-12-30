"""macOS window operations for the C++ host via ``pn_host_window_*`` ABI.

Python only talks to ``PnHost*``/native window handles through ctypes and never
imports AppKit, Foundation, WebKit, or PyObjC. Window ids exposed to callers are
the native window handles returned by ``pn_host_hwnd``.
"""

from __future__ import annotations

import ctypes as c
import json
import logging
import threading
from pathlib import Path
from typing import Any

from pywing.host.context import (
    PN_HOST_WINDOW_ALWAYS_ON_TOP,
    PN_HOST_WINDOW_CENTER,
    PN_HOST_WINDOW_CLOSE,
    PN_HOST_WINDOW_DECORATIONS,
    PN_HOST_WINDOW_FOCUS,
    PN_HOST_WINDOW_FORCE_CLOSE,
    PN_HOST_WINDOW_FULLSCREEN,
    PN_HOST_WINDOW_HIDE,
    PN_HOST_WINDOW_MAXIMIZE,
    PN_HOST_WINDOW_MINIMIZE,
    PN_HOST_WINDOW_RESIZABLE,
    PN_HOST_WINDOW_RESTORE,
    PN_HOST_WINDOW_SHOW,
    load_host_library,
)
from pywing.host.window_ops import WM_CLOSE, HostWindowController
from pywing.platforms.base import WindowRef
from pywing.ui.native import NativeUiError
from pywing.window import normalize_theme

logger = logging.getLogger("pywing.host.mac_window_ops")

_HANDLE_LOCK = threading.RLock()
_HANDLE_HOSTS: dict[int, tuple[int, Any]] = {}
_DEFAULT_DLL: Any = None


def register_window_handle(hwnd: int, host_ptr: int, dll: Any = None) -> None:
    hwnd = int(hwnd or 0)
    host_ptr = int(host_ptr or 0)
    if hwnd and host_ptr:
        with _HANDLE_LOCK:
            _HANDLE_HOSTS[hwnd] = (host_ptr, dll)


def unregister_window_handle(hwnd: int) -> None:
    with _HANDLE_LOCK:
        _HANDLE_HOSTS.pop(int(hwnd or 0), None)


def _default_dll() -> Any:
    global _DEFAULT_DLL
    if _DEFAULT_DLL is None:
        _DEFAULT_DLL = load_host_library()
    return _DEFAULT_DLL


def _lookup_host(hwnd: int, dll: Any = None) -> tuple[int, Any] | None:
    hwnd = int(hwnd or 0)
    if not hwnd:
        return None
    with _HANDLE_LOCK:
        entry = _HANDLE_HOSTS.get(hwnd)
    if entry is not None and entry[0]:
        return int(entry[0]), (dll or entry[1] or _default_dll())
    try:
        from pywing.window_api import get_window

        controller = get_window()
        states = getattr(controller, "window_states", None) or {}
        st = states.get(hwnd) or {}
        host_ptr = int(st.get("host_ptr") or 0)
        if not host_ptr and hwnd == int(getattr(controller, "hwnd", 0) or 0):
            host_ptr = int(getattr(controller, "_host_ptr", 0) or 0)
        if host_ptr:
            cdll = dll or getattr(controller, "_dll", None) or _default_dll()
            return host_ptr, cdll
    except Exception:  # noqa: BLE001
        pass
    return None


def _status(fn: Any, *args: Any) -> int:
    result = fn(*args)
    return int(result) if result is not None else 0


def _check(status: int, operation: str) -> None:
    if status < 0:
        raise NativeUiError(f"{operation} failed: status {status}")


def is_window(hwnd: int, dll: Any = None) -> bool:
    hwnd = int(hwnd or 0)
    if not hwnd:
        return False
    try:
        lib = dll
        if lib is None:
            with _HANDLE_LOCK:
                entry = _HANDLE_HOSTS.get(hwnd)
            if entry is not None and entry[1] is not None:
                lib = entry[1]
        if lib is None:
            lib = _default_dll()
        fn = getattr(lib, "pn_host_window_is_alive", None)
        if fn is None:
            return False
        return bool(fn(int(hwnd)))
    except Exception:  # noqa: BLE001
        return False


def _info_raw_for(
    hwnd: int, host_ptr: int, dll: Any
) -> dict[str, Any]:
    fn = getattr(dll, "pn_host_window_info_json", None)
    if fn is None or not host_ptr:
        return {}
    out = c.c_void_p()
    status = _status(fn, int(host_ptr), c.byref(out))
    if status < 0 or not out.value:
        if out.value:
            free_fn = getattr(dll, "pn_host_free_string", None)
            if free_fn is not None:
                try:
                    free_fn(int(host_ptr), out)
                except Exception:  # noqa: BLE001
                    pass
        return {}
    try:
        text = c.string_at(out.value).decode("utf-8", errors="replace")
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}
    finally:
        free_fn = getattr(dll, "pn_host_free_string", None)
        if free_fn is not None:
            try:
                free_fn(int(host_ptr), out)
            except Exception:  # noqa: BLE001
                pass


def _pick_int(mapping: dict[str, Any], keys: tuple[str, ...], default: int = 0) -> int:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            try:
                return int(round(float(mapping[key])))
            except (TypeError, ValueError):
                pass
    return default


def _pick_bool(
    mapping: dict[str, Any], keys: tuple[str, ...], default: bool
) -> bool:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return bool(mapping[key])
    return default


def _bounds_from_info(data: dict[str, Any]) -> dict[str, int] | None:
    candidates: list[dict[str, Any]] = []
    for key in ("bounds", "frame", "rect"):
        value = data.get(key)
        if isinstance(value, dict):
            candidates.append(value)
    candidates.append(data)
    for cand in candidates:
        width = _pick_int(cand, ("width", "w"), -1)
        height = _pick_int(cand, ("height", "h"), -1)
        size = cand.get("size")
        if isinstance(size, dict) and (width < 0 or height < 0):
            width = _pick_int(size, ("width", "w"), width)
            height = _pick_int(size, ("height", "h"), height)
        raw_origin = cand.get("origin")
        origin: dict[str, Any] = (
            raw_origin if isinstance(raw_origin, dict) else cand
        )
        x = _pick_int(origin, ("x", "left"), 0)
        y = _pick_int(origin, ("y", "top"), 0)
        if width >= 0 and height >= 0:
            return {"x": x, "y": y, "width": width, "height": height}
    return None


def _monitor_from_info(data: dict[str, Any]) -> dict[str, int] | None:
    for key in ("monitor", "work_area", "workArea", "screen"):
        value = data.get(key)
        if isinstance(value, dict):
            rect = _bounds_from_info(value)
            if rect and rect["width"] > 0 and rect["height"] > 0:
                return rect
    screen_w = _pick_int(data, ("screen_width", "screenWidth"), 0)
    screen_h = _pick_int(data, ("screen_height", "screenHeight"), 0)
    if screen_w > 0 and screen_h > 0:
        return {"x": 0, "y": 0, "width": screen_w, "height": screen_h}
    return None


def window_info_for_handle(hwnd: int, dll: Any = None) -> dict[str, Any]:
    loc = _lookup_host(hwnd, dll=dll)
    if loc is None:
        return {}
    return _info_raw_for(int(hwnd), loc[0], loc[1])


def is_window_visible(hwnd: int, dll: Any = None) -> bool:
    info = window_info_for_handle(hwnd, dll=dll)
    if info:
        return _pick_bool(info, ("visible", "is_visible"), False)
    return False


def is_iconic(hwnd: int, dll: Any = None) -> bool:
    info = window_info_for_handle(hwnd, dll=dll)
    if info:
        return _pick_bool(info, ("minimized", "is_minimized", "miniaturized"), False)
    return False


def is_zoomed(hwnd: int, dll: Any = None) -> bool:
    info = window_info_for_handle(hwnd, dll=dll)
    if info:
        return _pick_bool(info, ("maximized", "is_maximized", "zoomed"), False)
    return False


def close_window_handle(hwnd: int, *, force: bool = True, dll: Any = None) -> bool:
    loc = _lookup_host(hwnd, dll=dll)
    if loc is None:
        return False
    host_ptr, lib = loc
    fn = getattr(lib, "pn_host_window_action", None)
    if fn is None:
        return False
    action = PN_HOST_WINDOW_FORCE_CLOSE if force else PN_HOST_WINDOW_CLOSE
    try:
        return _status(fn, int(host_ptr), action, 1 if force else 0) >= 0
    except Exception:  # noqa: BLE001
        return False


def post_message(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> int:
    if int(msg) == WM_CLOSE:
        return int(close_window_handle(int(hwnd), force=bool(wparam)))
    return 0


def client_css_to_screen(
    hwnd: int, x: float, y: float, *, host_ptr: int = 0, dll: Any = None
) -> tuple[int, int]:
    hptr = int(host_ptr or 0)
    lib = dll
    if not hptr or lib is None:
        loc = _lookup_host(hwnd, dll=dll)
        if loc is not None:
            hptr = hptr or loc[0]
            lib = lib or loc[1]
    if lib is None:
        try:
            lib = _default_dll()
        except Exception:  # noqa: BLE001
            lib = None
    fn = getattr(lib, "pn_host_window_client_to_screen", None) if lib is not None else None
    if fn is None or not hptr:
        return int(round(x)), int(round(y))
    out_x = c.c_int(0)
    out_y = c.c_int(0)
    status = _status(fn, hptr, float(x), float(y), c.byref(out_x), c.byref(out_y))
    if status < 0:
        return int(round(x)), int(round(y))
    return int(out_x.value), int(out_y.value)


def get_window_bounds(hwnd: int) -> dict[str, int]:
    info = window_info_for_handle(hwnd)
    bounds = _bounds_from_info(info) if info else None
    return bounds or {"x": 0, "y": 0, "width": 0, "height": 0}


def set_client_size(hwnd: int, width: int, height: int) -> None:
    loc = _lookup_host(hwnd)
    if loc is None:
        return
    host_ptr, lib = loc
    fn = getattr(lib, "pn_host_window_set_content_size", None)
    if fn is not None:
        _check(
            _status(fn, host_ptr, max(1, int(width)), max(1, int(height))),
            "window set_content_size",
        )


def set_window_title(hwnd: int, title: str) -> None:
    loc = _lookup_host(hwnd)
    if loc is None:
        return
    host_ptr, lib = loc
    fn = getattr(lib, "pn_host_window_set_title", None)
    if fn is not None:
        _check(
            _status(fn, host_ptr, str(title).encode("utf-8")),
            "window set_title",
        )


def get_window_title(hwnd: int) -> str:
    info = window_info_for_handle(hwnd)
    return str(info.get("title") or "") if info else ""


class MacHostWindowController(HostWindowController):
    """WindowController backed by the macOS C++ ``pn_host_window_*`` functions."""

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
        super().__init__(
            hwnd,
            app=app,
            context=context,
            host_ptr=host_ptr,
            dll=dll,
            label=label,
            webview=webview,
            on_background=on_background,
            on_open=on_open,
        )
        if self._dll is None:
            self._dll = load_host_library()
        self._always_on_top = False
        if self.hwnd:
            self.window_states[self.hwnd]["always_on_top"] = False
            register_window_handle(self.hwnd, self._host_ptr, self._dll)
            self._apply_initial_limits(self.hwnd)

    def _apply_initial_limits(self, hwnd: int) -> None:
        min_size = self._wval(hwnd, "min_size", None)
        max_size = self._wval(hwnd, "max_size", None)
        try:
            if min_size is not None:
                self.set_min_size(*min_size, window=hwnd)
            if max_size is not None:
                self.set_max_size(*max_size, window=hwnd)
            if self._theme and self._theme != "system":
                self.set_theme(self._theme, window=hwnd)
        except Exception:  # noqa: BLE001
            logger.debug("failed to apply initial window options", exc_info=True)

    def _host_for(self, hwnd: int) -> tuple[int, Any]:
        host_ptr = int(
            self._wstate(hwnd).get("host_ptr")
            or (self._host_ptr if hwnd == self.hwnd else 0)
            or 0
        )
        lib = self._dll or _default_dll()
        if host_ptr and self._dll is not None:
            register_window_handle(hwnd, host_ptr, self._dll)
        return host_ptr, lib

    def _call(self, hwnd: int, name: str, *args: Any) -> int:
        host_ptr, lib = self._host_for(hwnd)
        fn = getattr(lib, name, None)
        if fn is None or not host_ptr:
            return 0
        status = _status(fn, host_ptr, *args)
        if status < 0:
            logger.debug("%s failed with status %s", name, status)
        return status

    def _action(self, hwnd: int, action: int, value: int = 1) -> int:
        return self._call(hwnd, "pn_host_window_action", int(action), int(value))

    def _info_raw(self, hwnd: int) -> dict[str, Any]:
        host_ptr, lib = self._host_for(hwnd)
        return _info_raw_for(hwnd, host_ptr, lib)

    def _is_alive(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        _ptr, lib = self._host_for(hwnd) if self.window_states.get(hwnd) else (0, self._dll)
        return is_window(hwnd, dll=lib or None)

    def show(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        self._action(hwnd, PN_HOST_WINDOW_SHOW, 1)
        self._action(hwnd, PN_HOST_WINDOW_FOCUS, 1)

    def hide(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._action(hwnd, PN_HOST_WINDOW_HIDE, 1)
        self._notify_background(True, hwnd)

    def close(self, window: WindowRef = None, *, force: bool = False) -> None:
        hwnd = self.resolve_window(window)
        self._action(
            hwnd,
            PN_HOST_WINDOW_FORCE_CLOSE if force else PN_HOST_WINDOW_CLOSE,
            1 if force else 0,
        )

    def resolve_close(
        self, request_id: str, allow: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        decision = self.close_requests.resolve(
            hwnd, str(request_id or ""), bool(allow)
        )
        if decision is True:
            self._action(hwnd, PN_HOST_WINDOW_FORCE_CLOSE, 1)

    def focus(self, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        self._action(hwnd, PN_HOST_WINDOW_FOCUS, 1)

    def quit(self) -> None:
        if self._dll is not None and self._host_ptr:
            self._dll.pn_host_post_quit(self._host_ptr)
        else:
            self.close(force=True)

    def get_info(self, *, window: WindowRef = None) -> dict[str, Any]:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        st = self._wstate(hwnd)
        bounds = _bounds_from_info(raw) if raw else None
        if bounds is None:
            bounds = st.get("bounds") or {
                "x": 0,
                "y": 0,
                "width": 0,
                "height": 0,
            }
        fullscreen = _pick_bool(
            raw, ("fullscreen", "is_fullscreen"), bool(st.get("fullscreen", self._fullscreen))
        )
        decorations = _pick_bool(
            raw, ("decorations",), bool(st.get("decorations", self._decorations))
        )
        resizable = _pick_bool(
            raw, ("resizable",), bool(st.get("resizable", self._resizable))
        )
        always_on_top = _pick_bool(
            raw,
            ("always_on_top", "alwaysOnTop", "topmost"),
            bool(st.get("always_on_top", False)),
        )
        return {
            "id": int(hwnd),
            "label": st.get("label", self._label),
            "title": str(raw.get("title") or st.get("title") or ""),
            "bounds": dict(bounds),
            "visible": _pick_bool(raw, ("visible", "is_visible"), True),
            "focused": _pick_bool(raw, ("focused", "is_focused"), False),
            "minimized": _pick_bool(
                raw, ("minimized", "is_minimized", "miniaturized"), False
            ),
            "maximized": bool(
                _pick_bool(raw, ("maximized", "is_maximized", "zoomed"), False)
                and not fullscreen
            ),
            "fullscreen": fullscreen,
            "decorations": decorations,
            "resizable": resizable,
            "always_on_top": always_on_top,
            "theme": st.get("theme", self._theme),
            "min_size": self._size_dict_for(st.get("min_size", self._min_size)),
            "max_size": self._size_dict_for(st.get("max_size", self._max_size)),
            "icon": st.get("icon", self._icon),
        }

    @staticmethod
    def _size_dict_for(size: tuple[int, int] | None) -> dict[str, int]:
        if size is None:
            return {"width": 0, "height": 0}
        return {"width": int(size[0]), "height": int(size[1])}

    def set_title(self, title: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._call(hwnd, "pn_host_window_set_title", str(title).encode("utf-8"))
        if hwnd in self.window_states:
            self.window_states[hwnd]["title"] = str(title)

    def get_title(self, *, window: WindowRef = None) -> str:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        if "title" in raw and raw["title"] is not None:
            return str(raw["title"])
        return str(self._wval(hwnd, "title", ""))

    def get_bounds(self, *, window: WindowRef = None) -> dict[str, int]:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        bounds = _bounds_from_info(raw) if raw else None
        if bounds is not None:
            if hwnd in self.window_states:
                self.window_states[hwnd]["bounds"] = bounds
            return bounds
        return dict(
            self._wval(
                hwnd, "bounds", {"x": 0, "y": 0, "width": 0, "height": 0}
            )
        )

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
        current = self.get_bounds(window=hwnd)
        px = current["x"] if x is None else int(x)
        py = current["y"] if y is None else int(y)
        pw = current["width"] if width is None else max(1, int(width))
        ph = current["height"] if height is None else max(1, int(height))
        has_pos = int(x is not None or y is not None)
        has_size = int(width is not None or height is not None)
        self._call(
            hwnd,
            "pn_host_window_set_rect",
            has_pos,
            px,
            py,
            has_size,
            pw,
            ph,
        )
        if hwnd in self.window_states:
            self.window_states[hwnd]["bounds"] = {
                "x": px,
                "y": py,
                "width": pw,
                "height": ph,
            }

    def center(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._action(hwnd, PN_HOST_WINDOW_CENTER, 1)

    def set_min_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = (max(0, int(width)), max(0, int(height)))
        if hwnd in self.window_states:
            self.window_states[hwnd]["min_size"] = value
        if hwnd == self.hwnd:
            self._min_size = value
        self._call(
            hwnd, "pn_host_window_set_limits", 0, int(value[0]), int(value[1])
        )

    def set_max_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = (max(0, int(width)), max(0, int(height)))
        if hwnd in self.window_states:
            self.window_states[hwnd]["max_size"] = value
        if hwnd == self.hwnd:
            self._max_size = value
        self._call(
            hwnd, "pn_host_window_set_limits", 1, int(value[0]), int(value[1])
        )

    def minimize(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(True, hwnd)
        self._action(hwnd, PN_HOST_WINDOW_MINIMIZE, 1)

    def maximize(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        self._action(hwnd, PN_HOST_WINDOW_MAXIMIZE, 1)

    def restore(self, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        self._notify_background(False, hwnd)
        self._action(hwnd, PN_HOST_WINDOW_RESTORE, 1)

    def is_minimized(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        return _pick_bool(raw, ("minimized", "is_minimized", "miniaturized"), False)

    def is_maximized(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        maximized = _pick_bool(raw, ("maximized", "is_maximized", "zoomed"), False)
        return maximized and not self.is_fullscreen(window=hwnd)

    def set_fullscreen(
        self, fullscreen: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        want = bool(fullscreen)
        if hwnd in self.window_states:
            self.window_states[hwnd]["fullscreen"] = want
        if hwnd == self.hwnd:
            self._fullscreen = want
        self._action(hwnd, PN_HOST_WINDOW_FULLSCREEN, 1 if want else 0)

    def set_decorations(
        self, decorations: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        if hwnd in self.window_states:
            self.window_states[hwnd]["decorations"] = bool(decorations)
        if hwnd == self.hwnd:
            self._decorations = bool(decorations)
        self._action(hwnd, PN_HOST_WINDOW_DECORATIONS, 1 if decorations else 0)

    def set_resizable(
        self, resizable: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        if hwnd in self.window_states:
            self.window_states[hwnd]["resizable"] = bool(resizable)
        if hwnd == self.hwnd:
            self._resizable = bool(resizable)
        self._action(hwnd, PN_HOST_WINDOW_RESIZABLE, 1 if resizable else 0)

    def set_always_on_top(
        self, always_on_top: bool, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        if hwnd in self.window_states:
            self.window_states[hwnd]["always_on_top"] = bool(always_on_top)
        if hwnd == self.hwnd:
            self._always_on_top = bool(always_on_top)
        self._action(hwnd, PN_HOST_WINDOW_ALWAYS_ON_TOP, 1 if always_on_top else 0)

    def is_always_on_top(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        return _pick_bool(
            raw,
            ("always_on_top", "alwaysOnTop", "topmost"),
            bool(self._wval(hwnd, "always_on_top", False)),
        )

    @staticmethod
    def _ex_topmost(hwnd: int) -> bool:
        return False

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
        super().set_material(value, window=hwnd)
        lib = self._dll
        fn = getattr(lib, "pn_host_window_set_material", None) if lib is not None else None
        if fn is not None:
            try:
                fn.argtypes = [c.c_void_p, c.c_char_p]
                fn.restype = c.c_int32
            except (AttributeError, TypeError):
                pass
        self._call(hwnd, "pn_host_window_set_material", normalized.encode("utf-8"))

    def set_theme(self, theme: str, *, window: WindowRef = None) -> None:
        hwnd = self.resolve_window(window)
        value = normalize_theme(theme)
        if hwnd in self.window_states:
            self.window_states[hwnd]["theme"] = value
        if hwnd == self.hwnd:
            self._theme = value
        self._call(hwnd, "pn_host_window_set_appearance", value.encode("utf-8"))

    def set_icon(
        self, icon: str | Path | None, *, window: WindowRef = None
    ) -> None:
        hwnd = self.resolve_window(window)
        value = None if icon is None else str(icon)
        if hwnd in self.window_states:
            self.window_states[hwnd]["icon"] = value
        if hwnd == self.hwnd:
            self._icon = value
        path_str = ""
        if value:
            path = Path(value).expanduser()
            if not path.is_absolute() and not path.exists():
                base_dir = getattr(self._app, "base_dir", None)
                if base_dir is not None and (Path(base_dir) / path).exists():
                    path = Path(base_dir) / path
            path_str = str(path.resolve()) if path.exists() else str(path)
        self._call(hwnd, "pn_host_window_set_icon", path_str.encode("utf-8"))

    def is_focused(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        return _pick_bool(raw, ("focused", "is_focused"), False)

    def is_visible(self, *, window: WindowRef = None) -> bool:
        hwnd = self.resolve_window(window)
        raw = self._info_raw(hwnd)
        return _pick_bool(raw, ("visible", "is_visible"), False)

    def current_monitor(self, *, window: WindowRef = None) -> dict[str, Any] | None:
        hwnd = self.resolve_window(window)
        return _monitor_from_info(self._info_raw(hwnd))

    def primary_monitor(self) -> dict[str, Any] | None:
        hwnd = int(self.hwnd or 0)
        if hwnd and self._is_alive(hwnd):
            return _monitor_from_info(self._info_raw(hwnd))
        return None

    def available_monitors(self) -> list[dict[str, Any]]:
        monitor = self.primary_monitor()
        return [monitor] if monitor is not None else []


__all__ = [
    "MacHostWindowController",
    "client_css_to_screen",
    "close_window_handle",
    "get_window_bounds",
    "get_window_title",
    "is_iconic",
    "is_window",
    "is_window_visible",
    "is_zoomed",
    "post_message",
    "register_window_handle",
    "set_client_size",
    "set_window_title",
    "unregister_window_handle",
    "window_info_for_handle",
]
