from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import win32con
import win32gui

from pywing.events import EMITTER
from pywing.window import WindowNotFoundError, normalize_theme

logger = logging.getLogger("pywing.win")

class WindowRuntimeMixin:
    def sync_bounds(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if not state or not state.get("view"):
            return
        w, h = self.get_client_size(hwnd)
        self.native.set_bounds(state["view"], w, h)

    def show_window_for(self, hwnd: int) -> None:
        self.apply_background_mode(hwnd, False)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        self.ensure_webview(hwnd)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001 — Windows often denies focus steals
            logger.debug("SetForegroundWindow denied", exc_info=True)

    def hide_window_for(self, hwnd: int) -> None:
        win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
        self.apply_background_mode(hwnd, True)

    def show_primary(self) -> None:
        if self.primary_hwnd and win32gui.IsWindow(self.primary_hwnd):
            self.show_window_for(self.primary_hwnd)

    def hide_primary(self) -> None:
        if self.primary_hwnd and win32gui.IsWindow(self.primary_hwnd):
            self.hide_window_for(self.primary_hwnd)

    def destroy_now(self, hwnd: int) -> None:
        if win32gui.IsWindow(hwnd):
            self.close_requests.clear(hwnd)
            self.destroy_window(hwnd)

    def quit_app(self) -> None:
        self.quitting = True
        if self.app.tray is not None and self.primary_hwnd:
            from pywing.platforms.win.tray_icon import remove_tray_icon

            remove_tray_icon(self.primary_hwnd)
        for hwnd in list(self.windows):
            if win32gui.IsWindow(hwnd):
                win32gui.DestroyWindow(hwnd)

    def resolve_window(self, ref=None) -> int:
        if ref is None:
            if self.primary_hwnd and self.primary_hwnd in self.windows and win32gui.IsWindow(self.primary_hwnd):
                return self.primary_hwnd
            raise WindowNotFoundError("no primary window")
        if isinstance(ref, bool):
            raise TypeError("window must be a window id, label or None")
        if isinstance(ref, int):
            if ref in self.windows and win32gui.IsWindow(ref):
                return ref
            raise WindowNotFoundError(f"no window with id {ref}")
        if isinstance(ref, str):
            for hwnd, state in self.windows.items():
                if state.get("label") == ref:
                    return hwnd
            raise WindowNotFoundError(f"no window with label {ref!r}")
        raise TypeError("window must be a window id, label or None")

    def _size_dict(self, size: tuple[int, int] | None) -> dict[str, int]:
        if size is None:
            return {"width": 0, "height": 0}
        return {"width": int(size[0]), "height": int(size[1])}

    def _apply_window_style(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None:
            return
        self.set_style(
            hwnd,
            self.desired_style(
                bool(state.get("decorations", True)),
                bool(state.get("resizable", True)),
                bool(state.get("fullscreen", False)),
            ),
        )

    def _apply_window_theme(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None:
            return
        theme = normalize_theme(state.get("theme", "system"))
        dark = theme == "dark" or (theme == "system" and self.system_prefers_dark())
        self.set_dark_mode(hwnd, dark)

    def _enter_fullscreen(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None or state.get("fullscreen"):
            return
        state["saved_bounds"] = self.get_bounds(hwnd)
        state["saved_style"] = self.get_style(hwnd)
        state["fullscreen"] = True
        self._apply_window_style(hwnd)
        monitor = self.monitor_bounds(hwnd)
        self.set_bounds(hwnd, monitor["x"], monitor["y"], monitor["width"], monitor["height"])

    def _exit_fullscreen(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None or not state.get("fullscreen"):
            return
        state["fullscreen"] = False
        self._apply_window_style(hwnd)
        saved = state.pop("saved_bounds", None)
        state.pop("saved_style", None)
        if saved is not None:
            self.set_bounds(hwnd, saved["x"], saved["y"], saved["width"], saved["height"])

    def _apply_window_icon(self, hwnd: int, icon) -> None:
        state = self.windows[hwnd]
        old = state.pop("hicon", None)
        if icon is None:
            try:
                self.apply_window_icon(hwnd, 0)
            except Exception:  # noqa: BLE001
                pass
            self.destroy_icon(old)
            state["icon"] = None
            return
        icon_path = Path(icon).expanduser()
        if not icon_path.is_absolute():
            icon_path = self.app.base_dir / icon_path
        try:
            hicon = self.load_window_icon(icon_path)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"window icon could not be loaded: {icon}") from exc
        self.apply_window_icon(hwnd, hicon)
        self.destroy_icon(old)
        state["hicon"] = hicon
        state["icon"] = str(icon)

    def window_info(self, hwnd: int) -> dict[str, Any]:
        state = self.windows[hwnd]
        bounds = self.get_bounds(hwnd)
        return {
            "id": hwnd,
            "label": state.get("label"),
            "title": win32gui.GetWindowText(hwnd),
            "bounds": bounds,
            "visible": bool(win32gui.IsWindowVisible(hwnd)),
            "focused": win32gui.GetForegroundWindow() == hwnd,
            "minimized": bool(win32gui.IsIconic(hwnd)),
            "maximized": self.is_zoomed(hwnd),
            "fullscreen": bool(state.get("fullscreen", False)),
            "decorations": bool(state.get("decorations", True)),
            "resizable": bool(state.get("resizable", True)),
            "always_on_top": bool(state.get("always_on_top", False)),
            "theme": state.get("theme", "system"),
            "min_size": self._size_dict(state.get("min_size")),
            "max_size": self._size_dict(state.get("max_size")),
            "icon": state.get("icon"),
        }

    def emit_close_request(self, hwnd: int) -> bool:
        request_id = self.close_requests.begin(hwnd)
        if request_id is None:
            return True
        state = self.windows.get(hwnd) or {}
        sent = EMITTER.emit(
            "close-requested",
            {
                "windowId": hwnd,
                "label": state.get("label", ""),
                "requestId": request_id,
            },
            window=hwnd,
        )
        if not sent:
            self.close_requests.resolve(hwnd, request_id, False)
            return False
        return True

    def run_window_op(self, op: str, payload: dict[str, Any]) -> Any:
        if op == "ui_call":
            return payload["fn"]()
        if op == "open":
            return self.create_window(payload["options"], primary=False)
        if op == "list":
            return [self.window_info(h) for h in list(self.windows) if win32gui.IsWindow(h)]
        if op == "quit":
            self.quit_app()
            return None
        if op == "primary_monitor":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.primary_monitor()
        if op == "available_monitors":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.available_monitors()
        hwnd = self.resolve_window(payload.get("window"))
        state = self.windows[hwnd]
        if op == "set_close_interception":
            self.close_requests.set_js_enabled(hwnd, bool(payload.get("enabled")))
            return None
        if op == "resolve_close":
            allow = self.close_requests.resolve(
                hwnd, str(payload.get("request_id", "")), bool(payload.get("allow"))
            )
            if allow is True:
                self.destroy_now(hwnd)
            return None
        if op == "current_monitor":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.current_monitor(hwnd)
        if op == "execute_js":
            view = state.get("view")
            if not view:
                raise RuntimeError("window webview is not ready")
            self.native.execute_script(view, str(payload.get("script") or ""))
            return None
        if op == "screenshot":
            view = state.get("view")
            if not view:
                raise RuntimeError("window webview is not ready")
            self.native.capture_preview(view, str(payload["path"]))
            return str(payload["path"])
        if op == "show":
            self.show_window_for(hwnd)
        elif op == "hide":
            self.hide_window_for(hwnd)
        elif op == "close":
            if payload.get("force"):
                self.destroy_now(hwnd)
            else:
                win32gui.SendMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        elif op == "focus":
            self.show_window_for(hwnd)
        elif op == "get_info":
            return self.window_info(hwnd)
        elif op == "get_label":
            return state.get("label", "")
        elif op == "set_title":
            win32gui.SetWindowText(hwnd, str(payload.get("title", "")))
        elif op == "get_title":
            return win32gui.GetWindowText(hwnd)
        elif op == "get_bounds":
            return self.get_bounds(hwnd)
        elif op == "set_bounds":
            current = self.get_bounds(hwnd)
            x = current["x"] if payload.get("x") is None else int(payload["x"])
            y = current["y"] if payload.get("y") is None else int(payload["y"])
            width = (
                current["width"]
                if payload.get("width") is None
                else max(1, int(payload["width"]))
            )
            height = (
                current["height"]
                if payload.get("height") is None
                else max(1, int(payload["height"]))
            )
            self.set_bounds(hwnd, x, y, width, height)
        elif op == "get_position":
            bounds = self.get_bounds(hwnd)
            return {"x": bounds["x"], "y": bounds["y"]}
        elif op == "set_position":
            current = self.get_bounds(hwnd)
            self.set_bounds(
                hwnd,
                int(payload["x"]),
                int(payload["y"]),
                current["width"],
                current["height"],
            )
        elif op == "get_size":
            bounds = self.get_bounds(hwnd)
            return {"width": bounds["width"], "height": bounds["height"]}
        elif op == "set_size":
            current = self.get_bounds(hwnd)
            self.set_bounds(
                hwnd,
                current["x"],
                current["y"],
                max(1, int(payload["width"])),
                max(1, int(payload["height"])),
            )
        elif op == "center":
            self.center_window(hwnd)
        elif op == "set_min_size":
            w = max(0, int(payload["width"]))
            h = max(0, int(payload["height"]))
            state["min_size"] = (w, h) if (w or h) else None
        elif op == "set_max_size":
            w = max(0, int(payload["width"]))
            h = max(0, int(payload["height"]))
            state["max_size"] = (w, h) if (w or h) else None
        elif op == "get_min_size":
            return self._size_dict(state.get("min_size"))
        elif op == "get_max_size":
            return self._size_dict(state.get("max_size"))
        elif op == "minimize":
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            self.apply_background_mode(hwnd, True)
        elif op == "maximize":
            if not state.get("fullscreen"):
                self.apply_background_mode(hwnd, False)
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                self.ensure_webview(hwnd)
        elif op == "restore":
            if state.get("fullscreen"):
                self._exit_fullscreen(hwnd)
            self.apply_background_mode(hwnd, False)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            self.ensure_webview(hwnd)
        elif op == "is_minimized":
            return bool(win32gui.IsIconic(hwnd))
        elif op == "is_maximized":
            return self.is_zoomed(hwnd) and not state.get("fullscreen", False)
        elif op == "set_fullscreen":
            if bool(payload.get("fullscreen")):
                self._enter_fullscreen(hwnd)
            else:
                self._exit_fullscreen(hwnd)
        elif op == "is_fullscreen":
            return bool(state.get("fullscreen", False))
        elif op == "set_decorations":
            state["decorations"] = bool(payload.get("decorations"))
            if not state.get("fullscreen"):
                self._apply_window_style(hwnd)
        elif op == "has_decorations":
            return bool(state.get("decorations", True))
        elif op == "set_resizable":
            state["resizable"] = bool(payload.get("resizable"))
            if not state.get("fullscreen"):
                self._apply_window_style(hwnd)
        elif op == "is_resizable":
            return bool(state.get("resizable", True))
        elif op == "set_always_on_top":
            state["always_on_top"] = bool(payload.get("always_on_top"))
            self.set_always_on_top(hwnd, state["always_on_top"])
        elif op == "is_always_on_top":
            return bool(state.get("always_on_top", False))
        elif op == "set_theme":
            state["theme"] = normalize_theme(payload.get("theme"))
            self._apply_window_theme(hwnd)
        elif op == "get_theme":
            return state.get("theme", "system")
        elif op == "set_icon":
            self._apply_window_icon(hwnd, payload.get("icon"))
        elif op == "is_focused":
            return win32gui.GetForegroundWindow() == hwnd
        elif op == "is_visible":
            return bool(win32gui.IsWindowVisible(hwnd))
        else:
            raise ValueError(f"unknown window operation: {op}")
        return None
