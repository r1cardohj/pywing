# ruff: noqa: E402
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pywing.platforms.linux.gtk_common import Gdk, Gtk, WindowState, _load_pixbuf
from pywing.window import WindowNotFoundError, WindowOptions, normalize_theme

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.linux")


class WindowOpsMixin:
    def show_primary(self) -> None:
            if self.primary_id in self.windows:
                self.show_window(None)

    def hide_primary(self) -> None:
            if self.primary_id in self.windows:
                self.hide_window(None)

    def open_window(self, options: WindowOptions) -> int:
            try:
                return self.create_window(options)
            except Exception:  # noqa: BLE001 — keep the original window alive
                logger.exception("failed to open Linux window")
                raise

    def _state(self, window=None) -> WindowState:
            if window is None:
                state = self.windows.get(self.primary_id)
                if state is None:
                    raise WindowNotFoundError("no primary window")
                return state
            if isinstance(window, bool):
                raise TypeError("window must be a window id, label or None")
            if isinstance(window, int):
                state = self.windows.get(window)
                if state is None:
                    raise WindowNotFoundError(f"no window with id {window}")
                return state
            if isinstance(window, str):
                for state in self.windows.values():
                    if state.label == window:
                        return state
                raise WindowNotFoundError(f"no window with label {window!r}")
            raise TypeError("window must be a window id, label or None")

    def _bounds(self, state: WindowState) -> dict[str, int]:
            x, y = state.window.get_position()
            width, height = state.window.get_size()
            return {
                "x": int(x),
                "y": int(y),
                "width": int(width),
                "height": int(height),
            }

    def show_window(self, window=None) -> None:
            state = self._state(window)
            state.window.deiconify()
            state.window.present()
            state.minimized = False

    def hide_window(self, window=None) -> None:
            self._state(window).window.hide()

    def close_window(self, window=None, force: bool = False) -> None:
            state = self._state(window)
            if force:
                state.window.destroy()
                return
            # GTK gtk_window_close dispatches delete-event asynchronously; run our
            # close policy synchronously so programmatic close is intercepted too.
            if self._on_delete(state.id):
                return
            state.force_close = True
            try:
                state.window.close()
            except Exception:
                state.force_close = False
                raise

    def set_close_interception(self, enabled: bool, window=None) -> None:
            state = self._state(window)
            self._close_requests.set_js_enabled(state.id, bool(enabled))

    def resolve_close(self, request_id: str, allow: bool, window=None) -> None:
            state = self._state(window)
            if self._close_requests.resolve(state.id, str(request_id), bool(allow)) is True:
                self.close_window(state.id, force=True)

    def focus_window(self, window=None) -> None:
            self.show_window(window)

    def set_title(self, title: str, window=None) -> None:
            self._state(window).window.set_title(str(title))

    def get_title(self, window=None) -> str:
            return str(self._state(window).window.get_title() or "")

    def get_label(self, window=None) -> str:
            return self._state(window).label

    def get_bounds(self, window=None) -> dict[str, int]:
            return self._bounds(self._state(window))

    def set_bounds(
            self,
            *,
            x: int | None = None,
            y: int | None = None,
            width: int | None = None,
            height: int | None = None,
            window=None,
        ) -> None:
            state = self._state(window)
            current = self._bounds(state)
            new_x = current["x"] if x is None else int(x)
            new_y = current["y"] if y is None else int(y)
            new_width = current["width"] if width is None else max(1, int(width))
            new_height = current["height"] if height is None else max(1, int(height))
            state.window.resize(new_width, new_height)
            state.window.move(new_x, new_y)

    def get_position(self, window=None) -> dict[str, int]:
            bounds = self._bounds(self._state(window))
            return {"x": bounds["x"], "y": bounds["y"]}

    def set_position(self, x: int, y: int, window=None) -> None:
            self.set_bounds(x=int(x), y=int(y), window=window)

    def get_size(self, window=None) -> dict[str, int]:
            bounds = self._bounds(self._state(window))
            return {"width": bounds["width"], "height": bounds["height"]}

    def set_size(self, width: int, height: int, window=None) -> None:
            self.set_bounds(width=int(width), height=int(height), window=window)

    def center(self, *, window=None) -> None:
            state = self._state(window)
            state.window.set_position(Gtk.WindowPosition.CENTER)

    def set_min_size(self, width: int, height: int, window=None) -> None:
            state = self._state(window)
            w = max(0, int(width))
            h = max(0, int(height))
            state.min_size = (w, h) if (w or h) else None
            self._apply_geometry_hints(state)

    def set_max_size(self, width: int, height: int, window=None) -> None:
            state = self._state(window)
            w = max(0, int(width))
            h = max(0, int(height))
            state.max_size = (w, h) if (w or h) else None
            self._apply_geometry_hints(state)

    def _apply_geometry_hints(self, state: WindowState) -> None:
            geom = Gdk.Geometry()
            hints = Gdk.WindowHints(0)
            if state.min_size is not None:
                geom.min_width = state.min_size[0]
                geom.min_height = state.min_size[1]
                hints |= Gdk.WindowHints.MIN_SIZE
                state.window.set_size_request(
                    state.min_size[0] or -1, state.min_size[1] or -1
                )
            if state.max_size is not None:
                if state.max_size[0]:
                    geom.max_width = state.max_size[0]
                if state.max_size[1]:
                    geom.max_height = state.max_size[1]
                hints |= Gdk.WindowHints.MAX_SIZE
            if hints:
                state.window.set_geometry_hints(None, geom, hints)

    @staticmethod
    def _size_dict(size: tuple[int, int] | None) -> dict[str, int]:
            if size is None:
                return {"width": 0, "height": 0}
            return {"width": int(size[0]), "height": int(size[1])}

    def get_min_size(self, window=None) -> dict[str, int]:
            return self._size_dict(self._state(window).min_size)

    def get_max_size(self, window=None) -> dict[str, int]:
            return self._size_dict(self._state(window).max_size)

    def minimize_window(self, window=None) -> None:
            state = self._state(window)
            state.window.iconify()
            state.minimized = True

    def maximize_window(self, window=None) -> None:
            state = self._state(window)
            if not state.fullscreen:
                state.window.maximize()
                state.maximized = True

    def restore_window(self, window=None) -> None:
            state = self._state(window)
            if state.fullscreen:
                self.set_fullscreen(False, window)
            state.window.deiconify()
            state.window.unmaximize()
            state.window.present()
            state.minimized = False
            state.maximized = False

    def is_minimized(self, window=None) -> bool:
            return bool(self._state(window).minimized)

    def is_maximized(self, window=None) -> bool:
            state = self._state(window)
            return bool(state.decorations and state.maximized and not state.fullscreen)

    def set_fullscreen(self, fullscreen: bool, window=None) -> None:
            state = self._state(window)
            desired = bool(fullscreen)
            if bool(state.fullscreen) == desired:
                return
            state.fullscreen = desired
            if desired:
                state.window.fullscreen()
            else:
                state.window.unfullscreen()

    def is_fullscreen(self, window=None) -> bool:
            return bool(self._state(window).fullscreen)

    def set_decorations(self, decorations: bool, window=None) -> None:
            state = self._state(window)
            state.decorations = bool(decorations)
            state.window.set_decorated(state.decorations)

    def has_decorations(self, window=None) -> bool:
            return bool(self._state(window).decorations)

    def set_resizable(self, resizable: bool, window=None) -> None:
            state = self._state(window)
            state.resizable = bool(resizable)
            state.window.set_resizable(state.resizable)

    def is_resizable(self, window=None) -> bool:
            return bool(self._state(window).resizable)

    def set_always_on_top(self, always_on_top: bool, window=None) -> None:
            state = self._state(window)
            state.always_on_top = bool(always_on_top)
            state.window.set_keep_above(state.always_on_top)

    def is_always_on_top(self, window=None) -> bool:
            return bool(self._state(window).always_on_top)

    def set_theme(self, theme: str, window=None) -> None:
            state = self._state(window)
            normalized = normalize_theme(theme)
            state.theme = normalized
            self._apply_theme(state.window, normalized)

    def get_theme(self, window=None) -> str:
            return self._state(window).theme

    @staticmethod
    def _apply_theme(window: Gtk.Window, theme: str) -> None:
            settings = Gtk.Settings.get_default()
            if settings is None:
                return
            if theme == "dark":
                settings.set_property("gtk-application-prefer-dark-theme", True)
            elif theme == "light":
                settings.set_property("gtk-application-prefer-dark-theme", False)

    def set_icon(self, icon, window=None) -> None:
            state = self._state(window)
            if icon is None:
                state.icon = None
                state.window.set_icon(None)
                return
            pixbuf = _load_pixbuf(Path(icon), self.app.base_dir)
            if pixbuf is None:
                raise ValueError(f"window icon could not be loaded: {icon}")
            state.window.set_icon(pixbuf)
            state.icon = str(icon)

    def is_focused(self, window=None) -> bool:
            return bool(self._state(window).focused)

    def is_visible(self, window=None) -> bool:
            return bool(self._state(window).window.get_visible())

    @staticmethod
    def _monitor_dict(monitor) -> dict[str, Any] | None:
            if monitor is None:
                return None
            geometry = monitor.get_geometry()
            try:
                work_area = monitor.get_workarea()
            except Exception:  # noqa: BLE001 — older GDK without workarea
                work_area = geometry
            name: str | None = None
            try:
                model = monitor.get_model()
                if model:
                    name = str(model)
            except Exception:  # noqa: BLE001
                name = None
            return {
                "name": name,
                "position": {"x": int(geometry.x), "y": int(geometry.y)},
                "size": {"width": int(geometry.width), "height": int(geometry.height)},
                "work_area": {
                    "position": {"x": int(work_area.x), "y": int(work_area.y)},
                    "size": {
                        "width": int(work_area.width),
                        "height": int(work_area.height),
                    },
                },
                "scale_factor": float(monitor.get_scale_factor()),
            }

    def current_monitor(self, window=None) -> dict[str, Any] | None:
            state = self._state(window)
            display = state.window.get_display() or Gdk.Display.get_default()
            gdk_window = state.window.get_window()
            if display is None or gdk_window is None:
                return None
            try:
                monitor = display.get_monitor_at_window(gdk_window)
            except Exception:  # noqa: BLE001 — monitor API missing/unsupported
                return None
            return self._monitor_dict(monitor)

    def primary_monitor(self) -> dict[str, Any] | None:
            display = Gdk.Display.get_default()
            if display is None:
                return None
            monitor = None
            try:
                monitor = display.get_primary_monitor()
            except Exception:  # noqa: BLE001 — fall back to the first monitor
                monitor = None
            if monitor is None and display.get_n_monitors() > 0:
                monitor = display.get_monitor(0)
            return self._monitor_dict(monitor)

    def available_monitors(self) -> list[dict[str, Any]]:
            display = Gdk.Display.get_default()
            if display is None:
                return []
            monitors: list[dict[str, Any]] = []
            for index in range(display.get_n_monitors()):
                item = self._monitor_dict(display.get_monitor(index))
                if item is not None:
                    monitors.append(item)
            return monitors

    def _window_info(self, state: WindowState) -> dict[str, Any]:
            bounds = self._bounds(state)
            return {
                "id": state.id,
                "label": state.label,
                "title": str(state.window.get_title() or ""),
                "bounds": bounds,
                "visible": bool(state.window.get_visible()),
                "focused": bool(state.focused),
                "minimized": bool(state.minimized),
                "maximized": bool(
                    state.decorations and state.maximized and not state.fullscreen
                ),
                "fullscreen": bool(state.fullscreen),
                "decorations": bool(state.decorations),
                "resizable": bool(state.resizable),
                "always_on_top": bool(state.always_on_top),
                "theme": state.theme,
                "min_size": self._size_dict(state.min_size),
                "max_size": self._size_dict(state.max_size),
                "icon": state.icon,
            }

    def window_info(self, window=None) -> dict[str, Any]:
            return self._window_info(self._state(window))

    def list_windows(self) -> list[dict[str, Any]]:
            return [self._window_info(state) for state in self.windows.values()]
