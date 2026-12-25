"""AppKit application host with WKWebView windows."""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import objc
from AppKit import (
    NSAboutPanelOptionApplicationName,
    NSAppearance,
    NSAppearanceNameAqua,
    NSAppearanceNameDarkAqua,
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSBitmapImageRep,
    NSCalibratedRGBColorSpace,
    NSClosableWindowMask,
    NSColor,
    NSEvent,
    NSEventModifierFlagCommand,
    NSEventModifierFlagOption,
    NSEventTypeApplicationDefined,
    NSFloatingWindowLevel,
    NSFont,
    NSImage,
    NSImageNameApplicationIcon,
    NSImageScaleProportionallyUpOrDown,
    NSImageView,
    NSMakeSize,
    NSMenu,
    NSMenuItem,
    NSMiniaturizableWindowMask,
    NSNormalWindowLevel,
    NSResizableWindowMask,
    NSScreen,
    NSStatusBar,
    NSTerminateCancel,
    NSTextAlignmentCenter,
    NSTextField,
    NSTitledWindowMask,
    NSVariableStatusItemLength,
    NSView,
    NSViewHeightSizable,
    NSViewWidthSizable,
    NSWindow,
    NSWindowCollectionBehaviorFullScreenPrimary,
    NSWindowStyleMaskBorderless,
)
from Foundation import (
    NSURL,
    NSMakePoint,
    NSMakeRect,
    NSObject,
    NSThread,
    NSTimer,
    NSURLRequest,
)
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
from pywing.events import EMITTER, EarlyEventBuffer, is_event_payload
from pywing.ipc import (
    cancel_all_for_app,
    cancel_window_for_app,
    tag_caller_window,
)
from pywing.menu import Menu, MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    ns_view_location,
    reset_menu_controller,
)
from pywing.platforms.mac.dev import ReloadServer
from pywing.platforms.mac.gif import GifError, decode_gif
from pywing.platforms.mac.resources import PywingSchemeHandler
from pywing.platforms.mac.window_controller import MacWindowController
from pywing.protocol import (
    PYWING_SCHEME,
    is_pywing_url,
    resolve_asset_root,
)
from pywing.security import (
    drop_untrusted_ipc,
    handle_new_window,
    policy_from_app,
    resolve_trusted_url,
)
from pywing.window import (
    WindowNotFoundError,
    WindowOptions,
    normalize_theme,
)
from pywing.window_api import (
    SELF_WINDOW,
    install_window_controller,
    reset_window_controller,
)

if TYPE_CHECKING:
    from pywing.app import App

logger = logging.getLogger("pywing.mac")
TRAY_ICON_SIZE = 18.0
"""Longest edge of a status bar image in points; the menu bar is about 22pt."""
_TRACE = os.environ.get("PYWING_TRACE") == "1"
_TRACE_OUT = os.environ.get("PYWING_TRACE_OUT")


def _navigation_url(action) -> str | None:
    try:
        request = action.request()
        url = request.URL() if request is not None else None
        if url is None:
            return None
        return str(url.absoluteString())
    except Exception:  # noqa: BLE001
        return None


def _trace(label: str) -> None:
    if not _TRACE:
        return
    line = f"{time.time():.6f} {label}"
    if _TRACE_OUT:
        try:
            with open(_TRACE_OUT, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass
    else:
        print(f"[pywing trace] {line}", flush=True)


def _fit_tray_image(image):
    """Scale an image into the status bar box, keeping its aspect ratio."""
    width, height = image.size()
    longest = max(width, height)
    if longest <= TRAY_ICON_SIZE:
        return image
    scale = TRAY_ICON_SIZE / longest
    # Copy first: named images such as the application icon are shared.
    fitted = image.copy()
    fitted.setSize_(NSMakeSize(width * scale, height * scale))
    return fitted


def _tray_image(icon: str | Path | None, base_dir: Path):
    image = None
    if icon:
        path = Path(icon).expanduser()
        if not path.is_absolute():
            path = base_dir / path
        image = NSImage.alloc().initWithContentsOfFile_(str(path))
        if image is None:
            logger.warning("tray icon could not be loaded: %s", path)
    if image is None:
        # The application icon is a 128pt bitmap that overflows the menu bar;
        # a template symbol also follows its light and dark appearance.
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "macwindow", None
        )
    if image is None:
        image = NSImage.imageNamed_(NSImageNameApplicationIcon)
    return None if image is None else _fit_tray_image(image)


def _color(rgb: tuple[int, int, int] | None) -> NSColor:
    if rgb is None:
        return NSColor.windowBackgroundColor()
    r, g, b = (channel / 255.0 for channel in rgb)
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r, g, b, 1.0)


_UNLIMITED_SIZE = 1.0e9


def _primary_screen_height() -> float:
    screens = NSScreen.screens()
    if not screens:
        return 0.0
    return float(screens[0].frame().size.height)


def _screen_to_monitor(screen) -> dict[str, Any]:
    """Convert an NSScreen into the public monitor dict (top-left coords)."""
    screen_height = _primary_screen_height()
    frame = screen.frame()
    visible = screen.visibleFrame()

    def _rect(rect) -> dict[str, Any]:
        return {
            "position": {
                "x": int(round(float(rect.origin.x))),
                "y": int(round(screen_height - (rect.origin.y + rect.size.height))),
            },
            "size": {
                "width": int(round(float(rect.size.width))),
                "height": int(round(float(rect.size.height))),
            },
        }

    frame_info = _rect(frame)
    visible_info = _rect(visible)
    name: str | None = None
    try:
        raw_name = screen.localizedName()
        if raw_name:
            name = str(raw_name)
    except Exception:  # noqa: BLE001 — localizedName is macOS 10.15+
        name = None
    return {
        "name": name,
        "position": frame_info["position"],
        "size": frame_info["size"],
        "work_area": visible_info,
        "scale_factor": float(screen.backingScaleFactor()),
    }


def _style_mask(decorations: bool, resizable: bool) -> int:
    if not decorations:
        return NSWindowStyleMaskBorderless
    style = NSTitledWindowMask | NSClosableWindowMask | NSMiniaturizableWindowMask
    if resizable:
        style |= NSResizableWindowMask
    return style


def _appearance_for_theme(theme: str):
    if theme == "dark":
        return NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua)
    if theme == "light":
        return NSAppearance.appearanceNamed_(NSAppearanceNameAqua)
    return None


def _window_icon_image(icon: str | Path, base_dir: Path):
    resolved = _resolve_asset(Path(icon), base_dir)
    image = NSImage.alloc().initWithContentsOfFile_(str(resolved))
    if image is None:
        logger.warning("window icon could not be loaded: %s", resolved)
    return image


def _resolve_asset(path: Path, base_dir: Path) -> Path:
    path = path.expanduser()
    return path if path.is_absolute() else base_dir / path


def _load_image(path: Path, base_dir: Path):
    resolved = _resolve_asset(path, base_dir)
    image = NSImage.alloc().initWithContentsOfFile_(str(resolved))
    if image is None:
        logger.warning("splash image could not be loaded: %s", resolved)
    return image


def _animation_frames(path: Path, base_dir: Path) -> list[tuple[bytes, Any]]:
    """Decode a GIF into one (pixels, NSImage) pair per frame.

    The pixel bytes are kept for as long as the image because
    NSBitmapImageRep does not promise to copy the buffer it is handed.
    """
    resolved = _resolve_asset(path, base_dir)
    try:
        gif = decode_gif(resolved.read_bytes())
    except (OSError, GifError) as error:
        logger.warning("splash animation could not be loaded (%s): %s", error, resolved)
        return []
    frames = []
    for rgba in gif.frames:
        rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
            [rgba, None, None, None, None],  # planes; the first one is the image
            gif.width,
            gif.height,
            8,
            4,
            True,
            False,
            NSCalibratedRGBColorSpace,
            gif.width * 4,
            32,
        )
        image = NSImage.alloc().initWithSize_(NSMakeSize(gif.width, gif.height))
        image.addRepresentation_(rep)
        frames.append((rgba, image))
    return frames


class PywingWindow(NSWindow):
    """NSWindow that also accepts key status while borderless."""

    def canBecomeKeyWindow(self) -> bool:
        return True

    def canBecomeMainWindow(self) -> bool:
        return True


class SplashAnimator:
    """Steps an NSImageView through preloaded frames on the main run loop."""

    def __init__(self, image_view: Any, frames: list[tuple[bytes, Any]], interval: float) -> None:
        self._image_view = image_view
        self._frames = frames
        self._index = 0
        self._timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
            interval, True, self._advance
        )

    def _advance(self, timer: Any) -> None:
        self._index = (self._index + 1) % len(self._frames)
        self._image_view.setImage_(self._frames[self._index][1])

    def stop(self) -> None:
        """Invalidate the timer. Must be called on the main thread."""
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        self._image_view = None
        self._frames = []


class MainThreadDispatcher(NSObject):
    """Run Python callbacks in AppKit's main run loop from any thread."""

    def init(self):
        self = objc.super(MainThreadDispatcher, self).init()
        if self is not None:
            self._callbacks = queue.SimpleQueue()
        return self

    @objc.python_method
    def schedule(self, callback) -> None:
        self._callbacks.put(callback)
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "drain", None, False
        )

    @objc.python_method
    def call(self, callback):
        """Run ``callback`` on the main thread and return its result."""
        if NSThread.isMainThread():
            return callback()
        box: dict[str, Any] = {}
        done = threading.Event()

        def task() -> None:
            try:
                box["value"] = callback()
            except BaseException as exc:  # noqa: BLE001 — re-raised on caller
                box["error"] = exc
            finally:
                done.set()

        self._callbacks.put(task)
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "drain", None, False
        )
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def drain(self) -> None:
        while True:
            try:
                callback = self._callbacks.get_nowait()
            except queue.Empty:
                return
            try:
                callback()
            except Exception:  # noqa: BLE001 — one callback must not stop AppKit
                logger.exception("main-thread callback failed")


class ScriptMessageHandler(NSObject):
    def initWithHost_windowID_(self, host, window_id: int):
        self = objc.super(ScriptMessageHandler, self).init()
        if self is not None:
            self.host = host
            self.window_id = window_id
        return self

    def userContentController_didReceiveScriptMessage_(self, controller, message) -> None:
        source = None
        try:
            frame = message.frameInfo()
            request = frame.request() if frame is not None else None
            url = request.URL() if request is not None else None
            if url is not None:
                source = str(url.absoluteString())
        except Exception:  # noqa: BLE001 — missing frame info is treated as untrusted
            source = None
        self.host.on_web_message(self.window_id, message.body(), source)


class NavigationDelegate(NSObject):
    def initWithHost_windowID_(self, host, window_id: int):
        self = objc.super(NavigationDelegate, self).init()
        if self is not None:
            self.host = host
            self.window_id = window_id
        return self

    def webView_didFinishNavigation_(self, webview, navigation) -> None:
        self.host.navigation_finished(self.window_id)

    def webView_didStartProvisionalNavigation_(self, webview, navigation) -> None:
        self.host.navigation_started(self.window_id)

    def webView_didFailProvisionalNavigation_withError_(self, webview, navigation, error) -> None:
        logger.error("WKWebView provisional navigation failed: %s", error)

    def webView_didFailNavigation_withError_(self, webview, navigation, error) -> None:
        logger.error("WKWebView navigation failed: %s", error)

    def webView_decidePolicyForNavigationAction_decisionHandler_(
        self, webview, action, decisionHandler
    ) -> None:
        url = _navigation_url(action)
        target = None
        try:
            target = action.targetFrame()
        except Exception:  # noqa: BLE001
            target = None
        if target is None:
            # New-window navigations are cancelled here; createWebView opens http(s).
            decisionHandler(0)
            return
        main = True
        try:
            main = bool(target.isMainFrame())
        except Exception:  # noqa: BLE001
            try:
                main = bool(target.mainFrame())
            except Exception:  # noqa: BLE001
                main = True
        if not main:
            decisionHandler(1)
            return
        if self.host.allow_navigation(url):
            decisionHandler(1)
        else:
            logger.warning("cancelled untrusted navigation")
            decisionHandler(0)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
        self, webview, configuration, action, features
    ):
        self.host.open_external_if_http(_navigation_url(action))
        return None


class WindowDelegate(NSObject):
    def initWithHost_windowID_(self, host, window_id: int):
        self = objc.super(WindowDelegate, self).init()
        if self is not None:
            self.host = host
            self.window_id = window_id
        return self

    def windowShouldClose_(self, window) -> bool:
        return self.host.window_should_close(self.window_id)

    def windowWillClose_(self, notification) -> None:
        self.host.window_closed(self.window_id)

    def windowWillEnterFullScreen_(self, notification) -> None:
        self.host.window_fullscreen_changed(self.window_id, True)

    def windowWillExitFullScreen_(self, notification) -> None:
        self.host.window_fullscreen_changed(self.window_id, False)

    def windowDidFailToEnterFullScreen_(self, window) -> None:
        self.host.window_fullscreen_changed(self.window_id, False)

    def windowDidFailToExitFullScreen_(self, window) -> None:
        self.host.window_fullscreen_changed(self.window_id, True)


class ApplicationDelegate(NSObject):
    def initWithHost_(self, host):
        self = objc.super(ApplicationDelegate, self).init()
        if self is not None:
            self.host = host
        return self

    def applicationShouldTerminate_(self, sender) -> int:
        # Route Dock Quit and other native termination through normal cleanup.
        self.host.quit_app()
        return NSTerminateCancel


class MenuActionHandler(NSObject):
    def initWithHost_(self, host):
        self = objc.super(MenuActionHandler, self).init()
        if self is not None:
            self.host = host
        return self

    def runMenuItem_(self, sender) -> None:
        try:
            token = int(str(sender.representedObject()))
        except (TypeError, ValueError):
            return
        self.host.run_menu_action(token)

    def showAbout_(self, sender) -> None:
        self.host.show_about()


@dataclass
class WindowState:
    id: int
    options: WindowOptions
    window: Any
    webview: Any
    window_delegate: Any
    navigation_delegate: Any
    message_handler: Any
    animator: Any | None = None
    label: str = "main"
    theme: str = "system"
    always_on_top: bool = False
    decorations: bool = True
    resizable: bool = True
    fullscreen: bool = False
    min_size: tuple[int, int] | None = None
    max_size: tuple[int, int] | None = None
    icon: str | None = None
    force_close: bool = False
    page_ready: bool = False


class MacHost:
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

    def install_main_menu(self, ns_app) -> None:
        title = self.app.options.title
        model = self.app.menu
        if model is None:
            # An empty app entry; augment_app_menu fills in the standard items.
            model = Menu((MenuItem("app", title, submenu=Menu(())),))
        main_menu = self.build_menu(model, title="")
        entries = list(model.items)
        pairs = [
            (index, entry, main_menu.itemAtIndex_(index))
            for index, entry in enumerate(entries)
        ]

        # AppKit draws the first menu as the application menu. Apps written
        # against the Windows menu bar often list "Window" first, so move an
        # explicit "app" entry to the front and give it the standard items.
        app_index, app_item = self._find_menu_item(pairs, "app")
        if app_item is None:
            app_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, None, ""
            )
            app_item.setSubmenu_(NSMenu.alloc().initWithTitle_(title))
            main_menu.insertItem_atIndex_(app_item, 0)
        elif app_index != 0:
            main_menu.removeItemAtIndex_(app_index)
            main_menu.insertItem_atIndex_(app_item, 0)
        self.augment_app_menu(app_item.submenu(), title)

        if not any(entry is not None and entry.id == "edit" for entry in model.items):
            edit = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "Edit", None, ""
            )
            edit.setSubmenu_(self.build_edit_menu())
            # Right after the application menu.
            main_menu.insertItem_atIndex_(edit, 1)

        _, window_item = self._find_menu_item(pairs, "window")
        if window_item is None:
            window_menu = self.build_window_menu()
            window_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "Window", None, ""
            )
            window_item.setSubmenu_(window_menu)
            main_menu.addItem_(window_item)
        else:
            window_menu = window_item.submenu()
            self.augment_window_menu(window_menu)
        ns_app.setWindowsMenu_(window_menu)
        ns_app.setMainMenu_(main_menu)

    @staticmethod
    def _find_menu_item(pairs, name: str):
        for position, entry, item in pairs:
            if entry is None or item.submenu() is None:
                continue
            if entry.id == name or (entry.label or "").lower() == name:
                return position, item
        return None, None

    @staticmethod
    def _responder_item(title: str, selector: str, key: str = "", modifiers=None):
        """Menu item with no target: AppKit walks the responder chain.

        That reaches the focused web view for editing and the key window or
        NSApplication for window and app actions.
        """
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, selector, key
        )
        if modifiers is not None:
            item.setKeyEquivalentModifierMask_(modifiers)
        return item

    def _action_menu_item(self, entry: MenuItem):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            entry.label, None, ""
        )
        item.setEnabled_(bool(entry.enabled))
        if entry.checked:
            item.setState_(1)  # NSControlStateValueOn
        token = id(entry)
        self._menu_items[token] = entry
        item.setRepresentedObject_(str(token))
        self._menu_items_by_id[entry.id] = item
        item.setTarget_(self._menu_handler)
        item.setAction_("runMenuItem:")
        if entry.action == "quit":
            item.setKeyEquivalent_("q")
        return item

    def augment_app_menu(self, menu, title: str) -> None:
        """Prepend About/Hide and make sure the app menu can always Quit."""
        about = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"About {title}", "showAbout:", ""
        )
        about.setTarget_(self._menu_handler)
        standard = (
            about,
            NSMenuItem.separatorItem(),
            self._responder_item(f"Hide {title}", "hide:", "h"),
            self._responder_item(
                "Hide Others",
                "hideOtherApplications:",
                "h",
                NSEventModifierFlagCommand | NSEventModifierFlagOption,
            ),
            self._responder_item("Show All", "unhideAllApplications:", ""),
            NSMenuItem.separatorItem(),
        )
        for index, item in enumerate(standard):
            menu.insertItem_atIndex_(item, index)
        if any(self._menu_action(item) == "quit" for item in menu.itemArray()):
            return
        last = menu.itemAtIndex_(menu.numberOfItems() - 1)
        if last is not None and not last.isSeparatorItem():
            menu.addItem_(NSMenuItem.separatorItem())
        quit_entry = MenuItem("quit", f"Quit {title}", action="quit")
        menu.addItem_(self._action_menu_item(quit_entry))

    def _menu_action(self, item):
        """The model action of a menu item built by build_menu, if any."""
        if item.target() is not self._menu_handler:
            return None
        try:
            token = int(str(item.representedObject()))
        except (TypeError, ValueError):
            return None
        entry = self._menu_items.get(token)
        return None if entry is None else entry.action

    def build_window_menu(self):
        """Standard window menu; AppKit appends the open window list."""
        window = NSMenu.alloc().initWithTitle_("Window")
        window.addItem_(self._responder_item("Minimize", "performMiniaturize:", "m"))
        window.addItem_(self._responder_item("Zoom", "performZoom:", ""))
        window.addItem_(NSMenuItem.separatorItem())
        window.addItem_(self._responder_item("Close Window", "performClose:", "w"))
        return window

    def augment_window_menu(self, menu) -> None:
        """Add Cmd-M / Cmd-W to a custom Window menu unless already bound."""
        keys = {
            item.keyEquivalent()
            for item in menu.itemArray()
            if not item.isSeparatorItem() and item.keyEquivalent()
        }
        additions = []
        if "m" not in keys:
            additions.append(
                self._responder_item("Minimize", "performMiniaturize:", "m")
            )
        if "w" not in keys:
            additions.append(
                self._responder_item("Close Window", "performClose:", "w")
            )
        if not additions:
            return
        if menu.numberOfItems():
            last = menu.itemAtIndex_(menu.numberOfItems() - 1)
            if last is not None and not last.isSeparatorItem():
                menu.addItem_(NSMenuItem.separatorItem())
        for item in additions:
            menu.addItem_(item)

    def show_about(self) -> None:
        NSApplication.sharedApplication().orderFrontStandardAboutPanelWithOptions_(
            {NSAboutPanelOptionApplicationName: self.app.options.title}
        )

    def build_edit_menu(self):
        """Standard Edit menu: macOS routes the clipboard shortcuts through it.

        A WKWebView implements copy:/paste:/selectAll: and friends but never
        sees Cmd-C, Cmd-V, Cmd-X, Cmd-A or Cmd-Z unless the main menu has
        items with those key equivalents. An app that defines its own
        top-level menu with the id "edit" keeps it.
        """
        edit = NSMenu.alloc().initWithTitle_("Edit")
        for label, selector, key in (
            ("Undo", "undo:", "z"),
            ("Redo", "redo:", "Z"),
            (None, None, None),
            ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"),
            ("Paste", "paste:", "v"),
            ("Select All", "selectAll:", "a"),
        ):
            if label is None:
                edit.addItem_(NSMenuItem.separatorItem())
                continue
            edit.addItem_(self._responder_item(label, selector, key))
        return edit

    def _build_popup_ns_menu(self, model: Menu):
        """Build a standalone NSMenu for popup: no action selectors, tagged ids."""
        ns_menu = NSMenu.alloc().initWithTitle_("")
        ns_menu.setAutoenablesItems_(False)
        for entry in model.items:
            if entry is None:
                ns_menu.addItem_(NSMenuItem.separatorItem())
                continue
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                entry.label, None, ""
            )
            item.setEnabled_(bool(entry.enabled))
            if entry.checked:
                item.setState_(1)
            if entry.submenu is not None:
                item.setSubmenu_(self._build_popup_ns_menu(entry.submenu))
            else:
                item.setRepresentedObject_(entry.id)
            ns_menu.addItem_(item)
        return ns_menu

    def _show_context_popup(self, model: Menu, x: float | None, y: float | None) -> str | None:
        # Runs on the AppKit main thread via _controller._submit. popUpMenuPositioningItem
        # is modal and returns the selected NSMenuItem (or None) without sending its action.
        state = self.windows.get(self.primary_id)
        if state is None or state.webview is None:
            raise RuntimeError("primary window is not available")
        ns_menu = self._build_popup_ns_menu(model)
        if x is not None and y is not None:
            view = state.webview
            lx, ly = ns_view_location(
                x, y, float(view.bounds().size.height), bool(view.isFlipped())
            )
            point = NSMakePoint(lx, ly)
            anchor_view = view
        else:
            point = NSEvent.mouseLocation()
            anchor_view = None
        selected = ns_menu.popUpMenuPositioningItem_atLocation_inView_(
            None, point, anchor_view
        )
        if selected is None:
            return None
        rep = selected.representedObject()
        return str(rep) if rep is not None else None

    def build_menu(self, model: Menu, *, title: str):
        native = NSMenu.alloc().initWithTitle_(title)
        for entry in model.items:
            if entry is None:
                native.addItem_(NSMenuItem.separatorItem())
                continue
            if entry.submenu is not None:
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    entry.label, None, ""
                )
                item.setEnabled_(bool(entry.enabled))
                item.setSubmenu_(self.build_menu(entry.submenu, title=entry.label))
            else:
                item = self._action_menu_item(entry)
            native.addItem_(item)
        return native

    def install_tray(self) -> None:
        options = self.app.tray
        if options is None:
            return
        status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength
        )
        button = status_item.button()
        image = _tray_image(options.icon, self.app.base_dir)
        if image is not None:
            button.setImage_(image)
        else:
            button.setTitle_(self.app.options.title)
        button.setToolTip_(options.tooltip or self.app.options.title)
        status_item.setMenu_(self.build_menu(options.menu or Menu.tray_default(), title=""))
        self._status_item = status_item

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

    def run_menu_action(self, token: int) -> None:
        item = self._menu_items.get(token)
        if item is None:
            return
        action = item.action
        if action == "show":
            self.show_primary()
        elif action == "hide":
            self.hide_primary()
        elif action == "quit":
            self.quit_app()
        elif callable(action):
            try:
                action()
            except Exception:  # noqa: BLE001 — match other backend behavior
                logger.exception("menu action failed: %s", item.id)

    def allow_navigation(self, url: str | None) -> bool:
        return policy_from_app(self.app).allow_toplevel_navigation(url)

    def open_external_if_http(self, url: str | None) -> None:
        handle_new_window(url)

    def on_web_message(self, window_id: int, raw, source_url: str | None = None) -> None:
        if drop_untrusted_ipc(source_url, policy_from_app(self.app)):
            return
        try:
            message = raw
            # The bridge sends a JSON string. Tolerate a double-encoded value too.
            for _ in range(2):
                if isinstance(message, str):
                    message = json.loads(message)
                else:
                    break
            if isinstance(message, dict):
                args = message.get("args")
                if isinstance(args, dict) and args.get("window") == SELF_WINDOW:
                    args = dict(args)
                    args["window"] = window_id
                    message = dict(message)
                    message["args"] = args
            self.app.router.dispatch(
                tag_caller_window(message, window_id),
                runtime=self.runtime,
                on_done=lambda payload, target=window_id: self.queue_message(
                    target, payload
                ),
            )
        except Exception:  # noqa: BLE001 — malformed JS messages must not kill AppKit
            logger.exception("failed to handle web message")

    def queue_message(self, window_id: int | None, payload: dict[str, Any]) -> None:
        if self._dispatcher is None:
            return
        self._dispatcher.schedule(lambda: self.deliver_message(window_id, payload))

    def _send_script(self, state: WindowState, script: str, window_id: int) -> None:
        try:
            state.webview.evaluateJavaScript_completionHandler_(
                script, self.javascript_completed
            )
        except Exception:  # noqa: BLE001 — a closing window can race a reply
            logger.exception("failed to deliver message to window %s", window_id)

    def deliver_message(self, window_id: int | None, payload: dict[str, Any]) -> None:
        targets = [window_id] if window_id is not None else list(self.windows)
        wire = json.dumps(payload, default=str)
        script = (
            "if (window.__pywingReceive) "
            f"window.__pywingReceive(JSON.parse({json.dumps(wire)}));"
        )
        for target in targets:
            state = self.windows.get(target)
            if state is None:
                continue
            if is_event_payload(payload) and not state.page_ready:
                self._early_events.buffer(target, payload)
                continue
            self._send_script(state, script, target)

    def _flush_early_events(self, window_id: int) -> None:
        state = self.windows.get(window_id)
        if state is None or not state.page_ready:
            return
        for payload in self._early_events.drain(window_id):
            wire = json.dumps(payload, default=str)
            script = (
                "if (window.__pywingReceive) "
                f"window.__pywingReceive(JSON.parse({json.dumps(wire)}));"
            )
            self._send_script(state, script, window_id)

    def navigation_started(self, window_id: int) -> None:
        cancel_window_for_app(self.app, window_id)
        state = self.windows.get(window_id)
        if state is not None:
            state.page_ready = False

    @staticmethod
    def javascript_completed(result, error) -> None:
        if error is not None:
            logger.error("WKWebView JavaScript delivery failed: %s", error)

    def navigation_finished(self, window_id: int) -> None:
        state = self.windows.get(window_id)
        if state is None:
            return
        if state.animator is not None:
            state.animator.stop()
            state.animator = None
        if state.window.contentView() is not state.webview:
            state.window.setContentView_(state.webview)
        current = None
        try:
            url = state.webview.URL()
            current = str(url.absoluteString()) if url is not None else None
        except Exception:  # noqa: BLE001
            current = None
        if policy_from_app(self.app).is_trusted_url(current):
            state.webview.evaluateJavaScript_completionHandler_(
                self._bridge_js, self.javascript_completed
            )
        state.page_ready = True
        self._flush_early_events(window_id)
        _trace("navigation-completed")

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

    def execute_js(self, script: str, window=None) -> None:
        state = self._state(window)
        self._send_script(state, str(script), state.id)

    def screenshot(self, path, window=None) -> str:
        import AppKit

        state = self._state(window)
        out = Path(str(path)).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(out) + ".partial")

        file_type = getattr(AppKit, "NSBitmapImageFileTypePNG", None)
        if file_type is None:
            file_type = AppKit.NSBitmapImageFileType.png

        def on_snapshot(image, error) -> None:
            try:
                if image is None or error is not None:
                    logger.error("WKWebView snapshot failed: %s", error)
                    return
                tiff = image.TIFFRepresentation()
                if tiff is None:
                    return
                rep = NSBitmapImageRep.alloc().initWithData_(tiff)
                if rep is None:
                    return
                png = rep.representationUsingType_properties_(file_type, None)
                if png is None:
                    return
                tmp.parent.mkdir(parents=True, exist_ok=True)
                if png.writeToFile_atomically_(str(tmp), True):
                    os.replace(tmp, out)
            except Exception:  # noqa: BLE001 — error surfaces as screenshot timeout
                logger.exception("failed to write macOS webview screenshot to %s", out)

        state.webview.takeSnapshotWithConfiguration_completionHandler_(None, on_snapshot)
        return str(out)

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
