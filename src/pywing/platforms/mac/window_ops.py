from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from AppKit import (
    NSApplication,
    NSClosableWindowMask,
    NSFloatingWindowLevel,
    NSMakeSize,
    NSNormalWindowLevel,
    NSScreen,
)
from Foundation import NSMakeRect

from pywing.platforms.mac.appkit_common import (
    _UNLIMITED_SIZE,
    WindowState,
    _appearance_for_theme,
    _primary_screen_height,
    _screen_to_monitor,
    _style_mask,
    _window_icon_image,
)
from pywing.window import WindowNotFoundError, WindowOptions, normalize_theme

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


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
                logger.exception("failed to open macOS window")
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
            frame = state.window.frame()
            screen_height = _primary_screen_height()
            return {
                "x": int(round(float(frame.origin.x))),
                "y": int(round(screen_height - (frame.origin.y + frame.size.height))),
                "width": int(round(float(frame.size.width))),
                "height": int(round(float(frame.size.height))),
            }

    def show_window(self, window=None) -> None:
            state = self._state(window)
            state.window.deminiaturize_(None)
            state.window.makeKeyAndOrderFront_(None)
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def hide_window(self, window=None) -> None:
            self._state(window).window.orderOut_(None)

    def close_window(self, window=None, force: bool = False) -> None:
            state = self._state(window)
            closable = bool(int(state.window.styleMask()) & NSClosableWindowMask)
            if force:
                state.force_close = True
                if closable:
                    state.window.performClose_(None)
                else:
                    state.window.close()
                return
            if closable:
                state.window.performClose_(None)
            elif self.window_should_close(state.id):
                state.force_close = True
                state.window.close()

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
            self._state(window).window.setTitle_(str(title))

    def get_title(self, window=None) -> str:
            return str(self._state(window).window.title())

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
            screen_height = _primary_screen_height()
            frame = NSMakeRect(
                new_x,
                screen_height - new_y - new_height,
                new_width,
                new_height,
            )
            state.window.setFrame_display_(frame, True)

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
            self._state(window).window.center()

    def set_min_size(self, width: int, height: int, window=None) -> None:
            state = self._state(window)
            w = max(0, int(width))
            h = max(0, int(height))
            state.min_size = (w, h) if (w or h) else None
            state.window.setMinSize_(NSMakeSize(w, h))

    def set_max_size(self, width: int, height: int, window=None) -> None:
            state = self._state(window)
            w = max(0, int(width))
            h = max(0, int(height))
            state.max_size = (w, h) if (w or h) else None
            state.window.setMaxSize_(
                NSMakeSize(
                    w if w else _UNLIMITED_SIZE,
                    h if h else _UNLIMITED_SIZE,
                )
            )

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
            self._state(window).window.miniaturize_(None)

    def maximize_window(self, window=None) -> None:
            state = self._state(window)
            if not state.fullscreen and not state.window.isZoomed():
                state.window.zoom_(None)

    def restore_window(self, window=None) -> None:
            state = self._state(window)
            if state.fullscreen:
                self.set_fullscreen(False, window)
            if state.window.isMiniaturized():
                state.window.deminiaturize_(None)
            if state.window.isZoomed():
                state.window.zoom_(None)
            state.window.makeKeyAndOrderFront_(None)

    def is_minimized(self, window=None) -> bool:
            return bool(self._state(window).window.isMiniaturized())

    def is_maximized(self, window=None) -> bool:
            state = self._state(window)
            return bool(state.decorations and state.window.isZoomed())

    def set_fullscreen(self, fullscreen: bool, window=None) -> None:
            state = self._state(window)
            desired = bool(fullscreen)
            if bool(state.fullscreen) == desired:
                return
            state.fullscreen = desired
            state.window.toggleFullScreen_(None)

    def is_fullscreen(self, window=None) -> bool:
            return bool(self._state(window).fullscreen)

    def window_fullscreen_changed(self, window_id: int, fullscreen: bool) -> None:
            state = self.windows.get(window_id)
            if state is not None:
                state.fullscreen = bool(fullscreen)

    def set_decorations(self, decorations: bool, window=None) -> None:
            state = self._state(window)
            state.decorations = bool(decorations)
            self._apply_style_mask(state)

    def has_decorations(self, window=None) -> bool:
            return bool(self._state(window).decorations)

    def set_resizable(self, resizable: bool, window=None) -> None:
            state = self._state(window)
            state.resizable = bool(resizable)
            self._apply_style_mask(state)

    def is_resizable(self, window=None) -> bool:
            return bool(self._state(window).resizable)

    def _apply_style_mask(self, state: WindowState) -> None:
            mask = _style_mask(state.decorations, state.resizable)
            if int(state.window.styleMask()) != mask:
                state.window.setStyleMask_(mask)

    def set_always_on_top(self, always_on_top: bool, window=None) -> None:
            state = self._state(window)
            state.always_on_top = bool(always_on_top)
            state.window.setLevel_(
                NSFloatingWindowLevel if state.always_on_top else NSNormalWindowLevel
            )

    def is_always_on_top(self, window=None) -> bool:
            return bool(self._state(window).always_on_top)

    def set_theme(self, theme: str, window=None) -> None:
            state = self._state(window)
            normalized = normalize_theme(theme)
            state.theme = normalized
            state.window.setAppearance_(_appearance_for_theme(normalized))

    def get_theme(self, window=None) -> str:
            return self._state(window).theme

    def set_icon(self, icon, window=None) -> None:
            state = self._state(window)
            if icon is None:
                state.icon = None
                state.window.setMiniwindowImage_(None)
                return
            image = _window_icon_image(icon, self.app.base_dir)
            if image is None:
                raise ValueError(f"window icon could not be loaded: {icon}")
            state.window.setMiniwindowImage_(image)
            state.icon = str(icon)

    def is_focused(self, window=None) -> bool:
            return bool(self._state(window).window.isKeyWindow())

    def is_visible(self, window=None) -> bool:
            return bool(self._state(window).window.isVisible())

    def current_monitor(self, window=None) -> dict[str, Any] | None:
            screen = self._state(window).window.screen()
            if screen is None:
                return None
            return _screen_to_monitor(screen)

    def primary_monitor(self) -> dict[str, Any] | None:
            screens = NSScreen.screens()
            if not screens:
                return None
            return _screen_to_monitor(screens[0])

    def available_monitors(self) -> list[dict[str, Any]]:
            return [_screen_to_monitor(screen) for screen in NSScreen.screens()]

    def _window_info(self, state: WindowState) -> dict[str, Any]:
            bounds = self._bounds(state)
            return {
                "id": state.id,
                "label": state.label,
                "title": str(state.window.title()),
                "bounds": bounds,
                "visible": bool(state.window.isVisible()),
                "focused": bool(state.window.isKeyWindow()),
                "minimized": bool(state.window.isMiniaturized()),
                "maximized": bool(state.decorations and state.window.isZoomed()),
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
