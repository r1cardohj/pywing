"""Platform-neutral window control surface for commands / tray actions.

The concrete controller is supplied by the active backend; this module only
holds the reference and the built-in invoke commands.
"""

from __future__ import annotations

from typing import Any

from pywing.commands import CommandRegistry, get_global_registry
from pywing.platforms.base import UnboundWindowController, WindowController
from pywing.window import WindowNotFoundError

# The frontend bridge sends this placeholder as ``window`` so a window command
# targets the calling web view. The host replaces it with the sender's id.
SELF_WINDOW = "__self__"

# The concrete methods and __abstractmethods__ reset are installed dynamically
# by platforms.base after ABCMeta has collected the abstract method names.
_UNBOUND = UnboundWindowController()  # ty: ignore[abstract-class-instantiation]
_controller: WindowController = _UNBOUND


def install_window_controller(controller: WindowController) -> None:
    """Install the backend's controller (called by the platform host)."""
    global _controller
    _controller = controller


def reset_window_controller() -> None:
    global _controller
    _controller = _UNBOUND


def get_window() -> WindowController:
    """Window control surface; operations raise until the app is running."""
    return _controller


def _ok() -> str:
    return "ok"


def install_window_commands(registry: CommandRegistry | None = None) -> None:
    """Register built-in window commands used by Python callers and the JS bridge."""
    reg = registry or get_global_registry()
    existing = set(reg.names())

    def show_window() -> str:
        get_window().show()
        return _ok()

    def hide_window() -> str:
        get_window().hide()
        return _ok()

    def quit_app() -> str:
        get_window().quit()
        return _ok()

    def open_window(
        title: str = "pywing",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
    ) -> str:
        get_window().open(title=title, width=int(width), height=int(height), url=url)
        return _ok()

    def window_open(
        label: str | None = None,
        title: str = "pywing",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
        x: int | None = None,
        y: int | None = None,
        min_width: int | None = None,
        min_height: int | None = None,
        max_width: int | None = None,
        max_height: int | None = None,
        resizable: bool = True,
        decorations: bool = True,
        always_on_top: bool = False,
        fullscreen: bool = False,
        theme: str = "system",
        icon: str | None = None,
    ) -> int:
        return int(
            get_window().open(
                label=label,
                title=title,
                width=int(width),
                height=int(height),
                url=url,
                debug=debug,
                x=None if x is None else int(x),
                y=None if y is None else int(y),
                min_width=None if min_width is None else int(min_width),
                min_height=None if min_height is None else int(min_height),
                max_width=None if max_width is None else int(max_width),
                max_height=None if max_height is None else int(max_height),
                resizable=bool(resizable),
                decorations=bool(decorations),
                always_on_top=bool(always_on_top),
                fullscreen=bool(fullscreen),
                theme=theme,
                icon=icon,
            )
        )

    def window_show(window: Any = None) -> str:
        get_window().show(window=window)
        return _ok()

    def window_hide(window: Any = None) -> str:
        get_window().hide(window=window)
        return _ok()

    def window_close(window: Any = None, force: bool = False) -> str:
        get_window().close(window=window, force=bool(force))
        return _ok()

    # Coroutine handlers with no internal await run to completion in FIFO order
    # on the single AsyncRuntime loop instead of concurrently in the executor.
    async def window_set_close_interception(
        enabled: bool = False, window: Any = None
    ) -> str:
        try:
            get_window().set_close_interception(bool(enabled), window=window)
        except WindowNotFoundError:
            pass
        return _ok()

    async def window_close_decision(
        request_id: str, allow: bool = False, window: Any = None
    ) -> str:
        if isinstance(request_id, str) and request_id:
            try:
                get_window().resolve_close(request_id, bool(allow), window=window)
            except WindowNotFoundError:
                pass
        return _ok()

    def window_focus(window: Any = None) -> str:
        get_window().focus(window=window)
        return _ok()

    def window_list() -> list[dict[str, Any]]:
        return get_window().list_windows()

    def window_get_info(window: Any = None) -> dict[str, Any]:
        return get_window().get_info(window=window)

    def window_get_label(window: Any = None) -> str:
        return get_window().get_label(window=window)

    def window_set_title(title: str, window: Any = None) -> str:
        get_window().set_title(str(title), window=window)
        return _ok()

    def window_get_title(window: Any = None) -> str:
        return get_window().get_title(window=window)

    def window_get_bounds(window: Any = None) -> dict[str, int]:
        return get_window().get_bounds(window=window)

    def window_set_bounds(
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window: Any = None,
    ) -> str:
        get_window().set_bounds(
            x=None if x is None else int(x),
            y=None if y is None else int(y),
            width=None if width is None else int(width),
            height=None if height is None else int(height),
            window=window,
        )
        return _ok()

    def window_get_position(window: Any = None) -> dict[str, int]:
        return get_window().get_position(window=window)

    def window_set_position(x: int, y: int, window: Any = None) -> str:
        get_window().set_position(int(x), int(y), window=window)
        return _ok()

    def window_get_size(window: Any = None) -> dict[str, int]:
        return get_window().get_size(window=window)

    def window_set_size(width: int, height: int, window: Any = None) -> str:
        get_window().set_size(int(width), int(height), window=window)
        return _ok()

    def window_center(window: Any = None) -> str:
        get_window().center(window=window)
        return _ok()

    def window_set_min_size(width: int, height: int, window: Any = None) -> str:
        get_window().set_min_size(int(width), int(height), window=window)
        return _ok()

    def window_set_max_size(width: int, height: int, window: Any = None) -> str:
        get_window().set_max_size(int(width), int(height), window=window)
        return _ok()

    def window_get_min_size(window: Any = None) -> dict[str, int]:
        return get_window().get_min_size(window=window)

    def window_get_max_size(window: Any = None) -> dict[str, int]:
        return get_window().get_max_size(window=window)

    def window_minimize(window: Any = None) -> str:
        get_window().minimize(window=window)
        return _ok()

    def window_maximize(window: Any = None) -> str:
        get_window().maximize(window=window)
        return _ok()

    def window_restore(window: Any = None) -> str:
        get_window().restore(window=window)
        return _ok()

    def window_is_minimized(window: Any = None) -> bool:
        return get_window().is_minimized(window=window)

    def window_is_maximized(window: Any = None) -> bool:
        return get_window().is_maximized(window=window)

    def window_set_fullscreen(fullscreen: bool, window: Any = None) -> str:
        get_window().set_fullscreen(bool(fullscreen), window=window)
        return _ok()

    def window_is_fullscreen(window: Any = None) -> bool:
        return get_window().is_fullscreen(window=window)

    def window_set_decorations(decorations: bool, window: Any = None) -> str:
        get_window().set_decorations(bool(decorations), window=window)
        return _ok()

    def window_has_decorations(window: Any = None) -> bool:
        return get_window().has_decorations(window=window)

    def window_set_resizable(resizable: bool, window: Any = None) -> str:
        get_window().set_resizable(bool(resizable), window=window)
        return _ok()

    def window_is_resizable(window: Any = None) -> bool:
        return get_window().is_resizable(window=window)

    def window_set_always_on_top(always_on_top: bool, window: Any = None) -> str:
        get_window().set_always_on_top(bool(always_on_top), window=window)
        return _ok()

    def window_is_always_on_top(window: Any = None) -> bool:
        return get_window().is_always_on_top(window=window)

    def window_set_theme(theme: str, window: Any = None) -> str:
        get_window().set_theme(str(theme), window=window)
        return _ok()

    def window_get_theme(window: Any = None) -> str:
        return get_window().get_theme(window=window)

    def window_set_icon(icon: str | None = None, window: Any = None) -> str:
        get_window().set_icon(icon, window=window)
        return _ok()

    def window_is_focused(window: Any = None) -> bool:
        return get_window().is_focused(window=window)

    def window_is_visible(window: Any = None) -> bool:
        return get_window().is_visible(window=window)

    def window_current_monitor(window: Any = None) -> dict[str, Any] | None:
        return get_window().current_monitor(window=window)

    def window_primary_monitor() -> dict[str, Any] | None:
        return get_window().primary_monitor()

    def window_available_monitors() -> list[dict[str, Any]]:
        return get_window().available_monitors()

    mapping = {
        "show_window": show_window,
        "hide_window": hide_window,
        "quit_app": quit_app,
        "open_window": open_window,
        "window_open": window_open,
        "window_show": window_show,
        "window_hide": window_hide,
        "window_close": window_close,
        "window_set_close_interception": window_set_close_interception,
        "window_close_decision": window_close_decision,
        "window_focus": window_focus,
        "window_list": window_list,
        "window_get_info": window_get_info,
        "window_get_label": window_get_label,
        "window_set_title": window_set_title,
        "window_get_title": window_get_title,
        "window_get_bounds": window_get_bounds,
        "window_set_bounds": window_set_bounds,
        "window_get_position": window_get_position,
        "window_set_position": window_set_position,
        "window_get_size": window_get_size,
        "window_set_size": window_set_size,
        "window_center": window_center,
        "window_set_min_size": window_set_min_size,
        "window_set_max_size": window_set_max_size,
        "window_get_min_size": window_get_min_size,
        "window_get_max_size": window_get_max_size,
        "window_minimize": window_minimize,
        "window_maximize": window_maximize,
        "window_restore": window_restore,
        "window_is_minimized": window_is_minimized,
        "window_is_maximized": window_is_maximized,
        "window_set_fullscreen": window_set_fullscreen,
        "window_is_fullscreen": window_is_fullscreen,
        "window_set_decorations": window_set_decorations,
        "window_has_decorations": window_has_decorations,
        "window_set_resizable": window_set_resizable,
        "window_is_resizable": window_is_resizable,
        "window_set_always_on_top": window_set_always_on_top,
        "window_is_always_on_top": window_is_always_on_top,
        "window_set_theme": window_set_theme,
        "window_get_theme": window_get_theme,
        "window_set_icon": window_set_icon,
        "window_is_focused": window_is_focused,
        "window_is_visible": window_is_visible,
        "window_current_monitor": window_current_monitor,
        "window_primary_monitor": window_primary_monitor,
        "window_available_monitors": window_available_monitors,
    }
    for name, handler in mapping.items():
        if name not in existing:
            reg.register(name, handler)
