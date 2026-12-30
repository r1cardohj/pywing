"""Window construction and WebView/native content assembly for macOS."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from AppKit import (
    NSBackingStoreBuffered,
    NSColor,
    NSFloatingWindowLevel,
    NSFont,
    NSImageScaleProportionallyUpOrDown,
    NSImageView,
    NSMakeSize,
    NSTextAlignmentCenter,
    NSTextField,
    NSView,
    NSViewHeightSizable,
    NSViewWidthSizable,
    NSWindowCollectionBehaviorFullScreenPrimary,
)
from Foundation import NSURL, NSMakePoint, NSMakeRect, NSURLRequest

from pywing.platforms.mac.appkit_common import (
    PywingWindow,
    ScriptMessageHandler,
    SplashAnimator,
    WindowDelegate,
    WindowState,
    _animation_frames,
    _appearance_for_theme,
    _color,
    _load_image,
    _primary_screen_height,
    _style_mask,
    _trace,
    _window_icon_image,
)
from pywing.protocol import PYWING_SCHEME
from pywing.security import policy_from_app, resolve_trusted_url
from pywing.ui.view import NativeView
from pywing.window import WindowOptions, normalize_theme, window_content

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


class WindowFactoryMixin:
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

        if options.always_on_top:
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
                NSMakeSize(max_w if max_w else 1.0e9, max_h if max_h else 1.0e9)
            )
        if theme != "system":
            window.setAppearance_(_appearance_for_theme(theme))

        icon_name = None
        if options.icon is not None:
            icon_image = _window_icon_image(options.icon, self.app.base_dir)
            if icon_image is not None:
                window.setMiniwindowImage_(icon_image)
                icon_name = str(options.icon)

        content = window_content(options)
        native_content = content if isinstance(content, NativeView) else None
        webview = None
        navigation_delegate = None
        message_handler = None
        if native_content is None:
            webview, navigation_delegate, message_handler = self._create_webview(
                window_id, options
            )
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
            always_on_top=bool(options.always_on_top),
            decorations=decorations,
            resizable=resizable,
            min_size=min_size,
            max_size=max_size,
            icon=icon_name,
        )
        self.windows[window_id] = state
        if primary:
            self.primary_id = window_id

        if native_content is not None:
            self._attach_native_content(window, state, native_content, width, height)
        elif self.app.splash is None or not primary:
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
        if native_content is None:
            self._load_webview_url(window_id, webview, options.url)
            _trace("webview-visible")
        self.app.plugins.window_ready(window_id)
        return window_id

    def _attach_native_content(
        self,
        window: Any,
        state: WindowState,
        view: NativeView,
        logical_width: int,
        logical_height: int,
    ) -> None:
        from pywing.platforms.mac.native_ui import NativeUiBackend

        scale = float(window.backingScaleFactor() or 1.0)
        post = (
            self._dispatcher.call
            if self._dispatcher is not None
            else (lambda fn: fn())
        )
        state.native_ui = NativeUiBackend(
            state.id,
            window,
            view,
            width=max(1, int(round(logical_width * scale))),
            height=max(1, int(round(logical_height * scale))),
            scale=scale,
            post=post,
        )

    def _ensure_bridge_js(self) -> str:
        if self._bridge_js is None:
            from pywing.bridge import bridge_source

            self._bridge_js = bridge_source()
        return self._bridge_js

    def _create_webview(self, window_id: int, options: WindowOptions):
        # Imported lazily so NativeView-only apps never load WebKit.framework or
        # the pyobjc WebKit bridge.
        from WebKit import (
            WKUserScript,
            WKUserScriptInjectionTimeAtDocumentStart,
            WKWebView,
            WKWebViewConfiguration,
        )

        from pywing.platforms.mac.navigation_delegate import NavigationDelegate

        configuration = WKWebViewConfiguration.alloc().init()
        content_controller = configuration.userContentController()
        message_handler = ScriptMessageHandler.alloc().initWithHost_windowID_(
            self, window_id
        )
        content_controller.addScriptMessageHandler_name_(message_handler, "pywing")
        script = WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
            self._ensure_bridge_js(), WKUserScriptInjectionTimeAtDocumentStart, False
        )
        content_controller.addUserScript_(script)
        configuration.preferences().setValue_forKey_(
            bool(options.debug), "developerExtrasEnabled"
        )
        if self._asset_root is not None:
            if self._scheme_handler is None:
                from pywing.platforms.mac.resources import PywingSchemeHandler

                self._scheme_handler = PywingSchemeHandler.alloc().initWithAssetRoot_(
                    self._asset_root
                )
            configuration.setURLSchemeHandler_forURLScheme_(
                self._scheme_handler, PYWING_SCHEME
            )

        frame = NSMakeRect(0, 0, int(options.width), int(options.height))
        webview = WKWebView.alloc().initWithFrame_configuration_(frame, configuration)
        webview.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        navigation_delegate = NavigationDelegate.alloc().initWithHost_windowID_(
            self, window_id
        )
        webview.setNavigationDelegate_(navigation_delegate)
        webview.setUIDelegate_(navigation_delegate)
        return webview, navigation_delegate, message_handler

    def _load_webview_url(self, window_id: int, webview: Any, url: str) -> None:
        target_url = resolve_trusted_url(
            url,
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
                NSMakeRect(
                    (width - image_size) / 2,
                    top - image_size,
                    image_size,
                    image_size,
                )
            )
            image_view.setImage_(image)
            image_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
            view.addSubview_(image_view)
            top -= image_size + gap

        rgb = self.app.background_rgb or (255, 255, 255)
        luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
        foreground = (
            NSColor.blackColor() if luminance > 0.55 else NSColor.whiteColor()
        )
        text = NSTextField.labelWithString_(splash.text or options.title)
        text.setFont_(NSFont.boldSystemFontOfSize_(24))
        text.setTextColor_(foreground)
        text.setAlignment_(NSTextAlignmentCenter)
        text.setFrame_(
            NSMakeRect(20, top - text_height, width - 40, text_height)
        )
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
