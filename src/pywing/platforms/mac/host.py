from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pywing.async_runtime import AsyncRuntime
from pywing.close_request import CloseRequestRegistry
from pywing.events import EarlyEventBuffer
from pywing.platforms.mac.appkit_common import _TRACE as _TRACE
from pywing.platforms.mac.appkit_common import _TRACE_OUT as _TRACE_OUT
from pywing.platforms.mac.appkit_common import _UNLIMITED_SIZE as _UNLIMITED_SIZE
from pywing.platforms.mac.appkit_common import TRAY_ICON_SIZE as TRAY_ICON_SIZE
from pywing.platforms.mac.appkit_common import (
    ApplicationDelegate as ApplicationDelegate,
)
from pywing.platforms.mac.appkit_common import (
    MainThreadDispatcher as MainThreadDispatcher,
)
from pywing.platforms.mac.appkit_common import MenuActionHandler as MenuActionHandler
from pywing.platforms.mac.appkit_common import PywingWindow as PywingWindow
from pywing.platforms.mac.appkit_common import (
    ScriptMessageHandler as ScriptMessageHandler,
)
from pywing.platforms.mac.appkit_common import SplashAnimator as SplashAnimator
from pywing.platforms.mac.appkit_common import WindowDelegate as WindowDelegate
from pywing.platforms.mac.appkit_common import WindowState as WindowState
from pywing.platforms.mac.appkit_common import _animation_frames as _animation_frames
from pywing.platforms.mac.appkit_common import (
    _appearance_for_theme as _appearance_for_theme,
)
from pywing.platforms.mac.appkit_common import _color as _color
from pywing.platforms.mac.appkit_common import _fit_tray_image as _fit_tray_image
from pywing.platforms.mac.appkit_common import _load_image as _load_image
from pywing.platforms.mac.appkit_common import _navigation_url as _navigation_url
from pywing.platforms.mac.appkit_common import (
    _primary_screen_height as _primary_screen_height,
)
from pywing.platforms.mac.appkit_common import _resolve_asset as _resolve_asset
from pywing.platforms.mac.appkit_common import _screen_to_monitor as _screen_to_monitor
from pywing.platforms.mac.appkit_common import _style_mask as _style_mask
from pywing.platforms.mac.appkit_common import _trace as _trace
from pywing.platforms.mac.appkit_common import _tray_image as _tray_image
from pywing.platforms.mac.appkit_common import _window_icon_image as _window_icon_image
from pywing.platforms.mac.menus_tray import MenuTrayMixin
from pywing.platforms.mac.runtime import MacRuntimeMixin
from pywing.platforms.mac.webview import WebViewMixin
from pywing.platforms.mac.window_controller import MacWindowController
from pywing.platforms.mac.window_factory import WindowFactoryMixin
from pywing.platforms.mac.window_ops import WindowOpsMixin

if TYPE_CHECKING:
    from pywing.app import App

__all__ = [
    "MacHost",
    "WindowState",
    "ApplicationDelegate",
    "MainThreadDispatcher",
    "MenuActionHandler",
    "PywingWindow",
    "ScriptMessageHandler",
    "SplashAnimator",
    "WindowDelegate",
    "TRAY_ICON_SIZE",
]


class MacHost(WindowFactoryMixin, MacRuntimeMixin, MenuTrayMixin, WebViewMixin, WindowOpsMixin):
    """Native macOS host. AppKit requires run() on the main thread."""

    def __init__(self, app: App) -> None:
        self.app = app
        self.runtime = AsyncRuntime()
        self.windows: dict[int, WindowState] = {}
        self._early_events = EarlyEventBuffer()
        self._close_requests = CloseRequestRegistry()
        self.primary_id = 0
        self._next_id = 1
        self._primary_url = "about:blank"
        self._asset_root: Any | None = None
        self._scheme_handler: Any | None = None
        self._dispatcher: Any | None = None
        self._controller: MacWindowController | None = None
        self._menu_handler: Any | None = None
        self._app_delegate: Any | None = None
        self._menu_items: dict[int, Any] = {}
        self._menu_items_by_id: dict[str, Any] = {}
        self._status_item: Any | None = None
        self._reload_server: Any | None = None
        self._quitting = False
        self._running = False
        self._bridge_js: str | None = None


def __getattr__(name: str) -> Any:
    if name == "NavigationDelegate":
        from pywing.platforms.mac.navigation_delegate import NavigationDelegate

        return NavigationDelegate
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
