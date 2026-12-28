from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSColor,
    NSEvent,
    NSEventTypeApplicationDefined,
    NSFloatingWindowLevel,
    NSFont,
    NSImageScaleProportionallyUpOrDown,
    NSImageView,
    NSMakeSize,
    NSStatusBar,
    NSTextAlignmentCenter,
    NSTextField,
    NSView,
    NSViewHeightSizable,
    NSViewWidthSizable,
    NSWindowCollectionBehaviorFullScreenPrimary,
)
from Foundation import NSURL, NSMakePoint, NSMakeRect, NSThread, NSURLRequest
from WebKit import (
    WKUserScript,
    WKUserScriptInjectionTimeAtDocumentStart,
    WKWebView,
    WKWebViewConfiguration,
)

from pywing.async_runtime import AsyncRuntime
from pywing.bridge import bridge_source as _bridge_source
from pywing.close_request import CloseRequestRegistry
from pywing.devprotocol import clear_dev_state, is_dev_mode
from pywing.events import EMITTER, EarlyEventBuffer
from pywing.ipc import cancel_all_for_app, cancel_window_for_app
from pywing.menu import MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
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
from pywing.platforms.mac.appkit_common import NavigationDelegate as NavigationDelegate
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
from pywing.platforms.mac.dev import ReloadServer
from pywing.platforms.mac.menus_tray import MenuTrayMixin
from pywing.platforms.mac.resources import PywingSchemeHandler
from pywing.platforms.mac.webview import WebViewMixin
from pywing.platforms.mac.window_controller import MacWindowController
from pywing.platforms.mac.window_ops import WindowOpsMixin
from pywing.protocol import PYWING_SCHEME, is_pywing_url, resolve_asset_root
from pywing.security import policy_from_app, resolve_trusted_url
from pywing.window import WindowOptions, normalize_theme
from pywing.window_api import install_window_controller, reset_window_controller

if TYPE_CHECKING:
    from pywing.app import App

logger = logging.getLogger("pywing.mac")


class MacHost(MenuTrayMixin, WebViewMixin, WindowOpsMixin):
    """Native macOS host. AppKit requires this object's run method on main thread."""

    def __init__(self, app: App) -> None:
            self.app = app
            self.runtime = AsyncRuntime()
            self.windows: dict[int, WindowState] = {}
            self._early_events = EarlyEventBuffer()
            self._close_requests = CloseRequestRegistry()
            self.primary_id = 0
            self._next_id = 1
            self._primary_url = "about:blank"
            self._asset_root: Path | None = None
            self._scheme_handler: Any | None = None
            self._dispatcher: Any | None = None
            self._controller: MacWindowController | None = None
            self._menu_handler: Any | None = None
            self._app_delegate: Any | None = None
            self._menu_items: dict[int, MenuItem] = {}
            self._menu_items_by_id: dict[str, Any] = {}
            self._status_item: Any | None = None
            self._reload_server: ReloadServer | None = None
            self._quitting = False
            self._running = False
            self._bridge_js = ""

    def run(self) -> None:
            if not NSThread.isMainThread():
                raise RuntimeError("App.run() must be called on the main thread on macOS")

            self._asset_root = None
            asset_error: FileNotFoundError | None = None
            try:
                self._asset_root = resolve_asset_root(
                    self.app.base_dir, self.app.frontend_dist
                )
            except FileNotFoundError as exc:
                asset_error = exc
            policy = policy_from_app(self.app)
            self._primary_url = resolve_trusted_url(
                self.app.options.url,
                self.app.base_dir,
                asset_root=self._asset_root,
                policy=policy,
                what="app URL",
            )
            if self._asset_root is None:
                if is_pywing_url(self._primary_url) and asset_error is not None:
                    raise asset_error

            self.runtime.start()
            self._dispatcher = MainThreadDispatcher.alloc().init()
            from pywing.platforms.mac.capabilities import create_mac_services

            services = create_mac_services(
                call_on_main=self._dispatcher.call,
                resolve_window=lambda ref: self._state(ref).window,
            )
            if not self.app.plugins.startup(
                app=self.app,
                registry=self.app.registry,
                base_dir=self.app.base_dir,
                services=services,
            ):
                self.app.plugins.shutdown()
                self.runtime.stop()
                return
            self._controller = MacWindowController(self._dispatcher.call)
            self._controller.bind(
                self,
                default_url=self._primary_url,
                default_debug=self.app.options.debug,
            )
            install_window_controller(self._controller)

            def _apply_checked(item_id: str, checked: bool) -> bool:
                item = self._menu_items_by_id.get(item_id)
                if item is None:
                    return False
                item.setState_(1 if checked else 0)
                return True

            def _apply_enabled(item_id: str, enabled: bool) -> bool:
                item = self._menu_items_by_id.get(item_id)
                if item is None:
                    return False
                item.setEnabled_(enabled)
                return True

            window_ctrl = self._controller
            install_menu_controller(
                RuntimeMenuController(
                    run_on_ui=lambda fn: window_ctrl._submit(lambda _host: fn()),
                    apply_checked=_apply_checked,
                    apply_enabled=_apply_enabled,
                    apply_popup=self._show_context_popup,
                )
            )
            EMITTER.set_transport(self.queue_message)
            self._bridge_js = _bridge_source()

            ns_app = NSApplication.sharedApplication()
            ns_app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
            self._app_delegate = ApplicationDelegate.alloc().initWithHost_(self)
            ns_app.setDelegate_(self._app_delegate)
            self._menu_handler = MenuActionHandler.alloc().initWithHost_(self)

            try:
                self.install_main_menu(ns_app)
                self.create_window(self.app.options, primary=True)
                self.install_tray()
                self.start_dev_reload()
                ns_app.finishLaunching()
                ns_app.activateIgnoringOtherApps_(True)
                self._running = True
                ns_app.run()
            finally:
                self._running = False
                self.shutdown()

    def create_window(self, options: WindowOptions, *, primary: bool = False) -> int:
            window_id = self._next_id
            self._next_id += 1
            label = options.label or ("main" if primary else f"window-{window_id}")
            if any(state.label == label for state in self.windows.values()):
                raise ValueError(f"window label already in use: {label!r}")
            width = max(200, int(options.width))
            height = max(120, int(options.height))
            theme = normalize_theme(options.theme)
            decorations = bool(options.decorations)
            resizable = bool(options.resizable)
            style = _style_mask(decorations, resizable)
            window = PywingWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(0, 0, width, height), style, NSBackingStoreBuffered, False
            )
            window.setReleasedWhenClosed_(False)
            window.setTitle_(options.title)
            window.setBackgroundColor_(_color(self.app.background_rgb))
            window.setCollectionBehavior_(NSWindowCollectionBehaviorFullScreenPrimary)
            window.center()
            if options.x is not None or options.y is not None:
                frame = window.frame()
                screen_height = _primary_screen_height()
                current_top = screen_height - (frame.origin.y + frame.size.height)
                x = frame.origin.x if options.x is None else float(options.x)
                top = current_top if options.y is None else float(options.y)
                window.setFrameOrigin_(
                    NSMakePoint(x, screen_height - top - frame.size.height)
                )

            always_on_top = bool(options.always_on_top)
            if always_on_top:
                window.setLevel_(NSFloatingWindowLevel)

            min_w = 0 if options.min_width is None else max(0, int(options.min_width))
            min_h = 0 if options.min_height is None else max(0, int(options.min_height))
            min_size = (min_w, min_h) if (min_w or min_h) else None
            if min_size is not None:
                window.setMinSize_(NSMakeSize(min_w, min_h))
            max_w = 0 if options.max_width is None else max(0, int(options.max_width))
            max_h = 0 if options.max_height is None else max(0, int(options.max_height))
            max_size = (max_w, max_h) if (max_w or max_h) else None
            if max_size is not None:
                window.setMaxSize_(
                    NSMakeSize(
                        max_w if max_w else _UNLIMITED_SIZE,
                        max_h if max_h else _UNLIMITED_SIZE,
                    )
                )
            if theme != "system":
                window.setAppearance_(_appearance_for_theme(theme))

            icon_name = None
            if options.icon is not None:
                icon_image = _window_icon_image(options.icon, self.app.base_dir)
                if icon_image is not None:
                    window.setMiniwindowImage_(icon_image)
                    icon_name = str(options.icon)

            configuration = WKWebViewConfiguration.alloc().init()
            content_controller = configuration.userContentController()
            message_handler = ScriptMessageHandler.alloc().initWithHost_windowID_(
                self, window_id
            )
            content_controller.addScriptMessageHandler_name_(message_handler, "pywing")
            script = WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
                self._bridge_js, WKUserScriptInjectionTimeAtDocumentStart, False
            )
            content_controller.addUserScript_(script)
            configuration.preferences().setValue_forKey_(
                bool(options.debug), "developerExtrasEnabled"
            )
            if self._asset_root is not None:
                if self._scheme_handler is None:
                    self._scheme_handler = PywingSchemeHandler.alloc().initWithAssetRoot_(
                        self._asset_root
                    )
                configuration.setURLSchemeHandler_forURLScheme_(
                    self._scheme_handler, PYWING_SCHEME
                )

            webview = WKWebView.alloc().initWithFrame_configuration_(
                NSMakeRect(0, 0, width, height), configuration
            )
            webview.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            navigation_delegate = NavigationDelegate.alloc().initWithHost_windowID_(
                self, window_id
            )
            webview.setNavigationDelegate_(navigation_delegate)
            webview.setUIDelegate_(navigation_delegate)
            window_delegate = WindowDelegate.alloc().initWithHost_windowID_(
                self, window_id
            )
            window.setDelegate_(window_delegate)

            state = WindowState(
                id=window_id,
                options=options,
                window=window,
                webview=webview,
                window_delegate=window_delegate,
                navigation_delegate=navigation_delegate,
                message_handler=message_handler,
                label=label,
                theme=theme,
                always_on_top=always_on_top,
                decorations=decorations,
                resizable=resizable,
                min_size=min_size,
                max_size=max_size,
                icon=icon_name,
            )
            self.windows[window_id] = state
            if primary:
                self.primary_id = window_id

            if self.app.splash is None or not primary:
                window.setContentView_(webview)
            else:
                splash_view, state.animator = self.create_splash(options, width, height)
                window.setContentView_(splash_view)
                _trace("first-visible")

            window.makeKeyAndOrderFront_(None)
            if options.fullscreen:
                state.fullscreen = True
                window.toggleFullScreen_(None)
            _trace("window-shown")
            target_url = resolve_trusted_url(
                options.url,
                self.app.base_dir,
                asset_root=self._asset_root,
                policy=policy_from_app(self.app),
                what="window URL",
            )
            target = NSURL.URLWithString_(target_url)
            if target is None:
                raise ValueError(f"invalid app URL: {target_url}")
            if target_url == "about:blank":
                webview.loadHTMLString_baseURL_("", None)
            elif target.isFileURL():
                raise ValueError(
                    f"file:// documents are not allowed ({target_url}). "
                    "Serve local HTML through pywing://localhost/."
                )
            else:
                webview.loadRequest_(NSURLRequest.requestWithURL_(target))
            _trace("webview-visible")
            self.app.plugins.window_ready(window_id)
            return window_id

    def create_splash(self, options: WindowOptions, width: int, height: int):
            """Build the splash view; returns it with the animator driving it, if any."""
            splash = self.app.splash
            assert splash is not None
            view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, width, height))
            frames: list[tuple[bytes, Any]] = []
            image = None
            if splash.image_path is not None:
                image = _load_image(splash.image_path, self.app.base_dir)
            elif splash.animation_path is not None:
                frames = _animation_frames(splash.animation_path, self.app.base_dir)
                if frames:
                    image = frames[0][1]
                else:
                    image = _load_image(splash.animation_path, self.app.base_dir)

            # Stack image, title and subtitle top-down around the vertical centre
            # (AppKit's y axis points up) so that no two of them can overlap.
            image_size, gap = 96.0, 12.0
            text_height, subtitle_height, subtitle_gap = 32.0, 22.0, 2.0
            total = (image_size + gap if image is not None else 0.0) + text_height
            if splash.subtitle is not None:
                total += subtitle_gap + subtitle_height
            top = (height + total) / 2

            image_view = None
            if image is not None:
                image_view = NSImageView.alloc().initWithFrame_(
                    NSMakeRect((width - image_size) / 2, top - image_size, image_size, image_size)
                )
                image_view.setImage_(image)
                image_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
                view.addSubview_(image_view)
                top -= image_size + gap

            rgb = self.app.background_rgb or (255, 255, 255)
            luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
            foreground = NSColor.blackColor() if luminance > 0.55 else NSColor.whiteColor()
            text = NSTextField.labelWithString_(splash.text or options.title)
            text.setFont_(NSFont.boldSystemFontOfSize_(24))
            text.setTextColor_(foreground)
            text.setAlignment_(NSTextAlignmentCenter)
            text.setFrame_(NSMakeRect(20, top - text_height, width - 40, text_height))
            view.addSubview_(text)
            top -= text_height + subtitle_gap
            if splash.subtitle is not None:
                subtitle = NSTextField.labelWithString_(splash.subtitle)
                subtitle.setFont_(NSFont.systemFontOfSize_(13))
                subtitle.setTextColor_(foreground)
                subtitle.setAlignment_(NSTextAlignmentCenter)
                subtitle.setFrame_(
                    NSMakeRect(20, top - subtitle_height, width - 40, subtitle_height)
                )
                view.addSubview_(subtitle)
            animator = None
            if image_view is not None and len(frames) > 1:
                animator = SplashAnimator(
                    image_view, frames, splash.frame_interval_ms / 1000.0
                )
            return view, animator

    def start_dev_reload(self) -> None:
            if not is_dev_mode():
                return
            root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
            self._reload_server = ReloadServer(root, self.schedule_reload)
            try:
                self._reload_server.start()
            except OSError:
                logger.exception("dev reload socket could not be started")
                self._reload_server = None

    def schedule_reload(self) -> None:
            if self._dispatcher is not None:
                self._dispatcher.schedule(self.reload_ui)

    def reload_ui(self) -> None:
            for state in list(self.windows.values()):
                state.webview.reload()

    def quit_app(self) -> None:
            self._quitting = True
            for state in list(self.windows.values()):
                try:
                    state.window.close()
                except Exception:  # noqa: BLE001 — one stubborn window must not block quit
                    logger.exception("failed to close window %s", state.id)
            # window_closed() normally stops the loop once the last window goes;
            # stop it here too so quit can never hang with no windows left.
            if self._running:
                self.stop_running_app()

    def _emit_close_request(self, window_id: int, label: str) -> bool:
            request_id = self._close_requests.begin(window_id)
            if request_id is None:
                return True
            sent = EMITTER.emit(
                "close-requested",
                {"windowId": window_id, "label": label, "requestId": request_id},
                window=window_id,
            )
            if not sent:
                self._close_requests.resolve(window_id, request_id, False)
                return False
            return True

    def window_should_close(self, window_id: int) -> bool:
            state = self.windows.get(window_id)
            if state is None:
                return True
            if state.force_close:
                state.force_close = False
                return True
            if self._quitting:
                return True
            if (
                window_id == self.primary_id
                and self.app.options.close_to_tray
                and self.app.tray is not None
            ):
                self.hide_primary()
                return False
            if (
                self._close_requests.is_js_enabled(window_id)
                and self._emit_close_request(window_id, state.label)
            ):
                return False
            return True

    def stop_running_app(self) -> None:
            ns_app = NSApplication.sharedApplication()
            ns_app.stop_(None)
            # stop() only takes effect after another event reaches the run loop.
            wake = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                NSEventTypeApplicationDefined,
                NSMakePoint(0, 0),
                0,
                0,
                0,
                None,
                0,
                0,
                0,
            )
            if wake is not None:
                ns_app.postEvent_atStart_(wake, True)

    def window_closed(self, window_id: int) -> None:
            cancel_window_for_app(self.app, window_id)
            self._close_requests.clear(window_id)
            self._early_events.discard(window_id)
            state = self.windows.pop(window_id, None)
            if state is None:
                return
            if state.animator is not None:
                state.animator.stop()
            state.window.setDelegate_(None)
            state.webview.setNavigationDelegate_(None)
            state.webview.configuration().userContentController().removeScriptMessageHandlerForName_(
                "pywing"
            )
            if window_id == self.primary_id:
                self.primary_id = 0
            if not self.windows and self._running:
                self.stop_running_app()

    def shutdown(self) -> None:
            cancel_all_for_app(self.app)
            self.app.plugins.shutdown()
            EMITTER.set_transport(None)
            if self._reload_server is not None:
                self._reload_server.close()
                self._reload_server = None
            for state in list(self.windows.values()):
                try:
                    state.force_close = True
                    state.window.close()
                except Exception:  # noqa: BLE001
                    logger.exception("window cleanup failed")
            self.windows.clear()
            if self._status_item is not None:
                NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
                self._status_item = None
            if self._controller is not None:
                self._controller.unbind()
            # Replies from commands that finish after this point are dropped
            # instead of piling up on a run loop that no longer drains them.
            self._dispatcher = None
            NSApplication.sharedApplication().setDelegate_(None)
            self._app_delegate = None
            reset_window_controller()
            reset_menu_controller()
            self.runtime.stop()
            if is_dev_mode():
                root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
                clear_dev_state(root)
