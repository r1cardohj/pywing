from __future__ import annotations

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
    NSAppearance,
    NSAppearanceNameAqua,
    NSAppearanceNameDarkAqua,
    NSBitmapImageRep,
    NSCalibratedRGBColorSpace,
    NSClosableWindowMask,
    NSColor,
    NSImage,
    NSImageNameApplicationIcon,
    NSMakeSize,
    NSMiniaturizableWindowMask,
    NSResizableWindowMask,
    NSScreen,
    NSTerminateCancel,
    NSTitledWindowMask,
    NSWindow,
    NSWindowStyleMaskBorderless,
)
from Foundation import NSObject, NSThread, NSTimer

from pywing.platforms.mac.gif import GifError, decode_gif
from pywing.window import WindowOptions

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


TRAY_ICON_SIZE = 18.0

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
