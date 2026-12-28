from __future__ import annotations

import logging
import os
import queue
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

import win32gui

from pywing.close_request import CloseRequestRegistry
from pywing.events import EMITTER, EarlyEventBuffer
from pywing.menu import Menu, MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.win.menu_runtime import MenuRuntimeMixin
from pywing.platforms.win.native import Native
from pywing.platforms.win.webview_runtime import WebViewRuntimeMixin
from pywing.platforms.win.window_controller import Win32WindowController
from pywing.platforms.win.window_factory import WindowFactoryMixin
from pywing.platforms.win.window_runtime import WindowRuntimeMixin
from pywing.startup_trace import trace as _startup_trace
from pywing.ui.view import NativeView
from pywing.window import window_content
from pywing.window_api import install_window_controller, reset_window_controller

if TYPE_CHECKING:
    from pywing.app import App
    from pywing.async_runtime import AsyncRuntime

logger = logging.getLogger("pywing.win")

class _WindowsRuntime(WebViewRuntimeMixin, WindowRuntimeMixin, MenuRuntimeMixin, WindowFactoryMixin):
    def __init__(self, app: App) -> None:
        self._initialized = False
        self.app = app
        _startup_trace("host-ui-begin")

        import pythoncom
        self.pythoncom = pythoncom

        from pywing.platforms.win import gdiplus
        self.gdiplus = gdiplus

        from pywing.platforms.win.loop import run_message_loop
        self.run_message_loop = run_message_loop

        from pywing.platforms.win.splash_renderer import (
            SplashRenderer,
            splash_colors,
            start_animation_timer,
            stop_animation_timer,
        )
        self.SplashRenderer = SplashRenderer
        self.splash_colors = splash_colors
        self.start_animation_timer = start_animation_timer
        self.stop_animation_timer = stop_animation_timer

        from pywing.platforms.win.win32_window import (
            apply_min_max_info,
            apply_window_icon,
            center_window,
            create_main_window,
            desired_style,
            destroy_icon,
            destroy_window,
            get_bounds,
            get_client_size,
            get_style,
            is_zoomed,
            load_window_icon,
            message_box_error,
            monitor_bounds,
            set_always_on_top,
            set_bounds,
            set_dark_mode,
            set_style,
            show_window,
            system_prefers_dark,
        )
        self.apply_min_max_info = apply_min_max_info
        self.apply_window_icon = apply_window_icon
        self.center_window = center_window
        self.create_main_window = create_main_window
        self.desired_style = desired_style
        self.destroy_icon = destroy_icon
        self.destroy_window = destroy_window
        self.get_bounds = get_bounds
        self.get_client_size = get_client_size
        self.get_style = get_style
        self.is_zoomed = is_zoomed
        self.load_window_icon = load_window_icon
        self.message_box_error = message_box_error
        self.monitor_bounds = monitor_bounds
        self.set_always_on_top = set_always_on_top
        self.set_bounds = set_bounds
        self.set_dark_mode = set_dark_mode
        self.set_style = set_style
        self.show_window = show_window
        self.system_prefers_dark = system_prefers_dark

        pythoncom.CoInitialize()

        _startup_trace("host-com-initialized")

        self.native = Native()

        _startup_trace("host-native-shim-loaded")

        self.gdi_token = 0

        if app.splash and (app.splash.image_path or app.splash.animation_path):
            self.gdi_token = gdiplus.startup()

        self.bridge_js: str | None = None

        self.user_data = Path(tempfile.gettempdir()) / "pywing" / "webview2"

        self.primary_native = isinstance(window_content(app.options), NativeView)

        self.asset_root: Path | None = None

        self.asset_error: FileNotFoundError | None = None

        self.policy = None

        self.primary_url = "about:blank"

        if not self.primary_native:
            from pywing.protocol import is_pywing_url, resolve_asset_root
            from pywing.security import policy_from_app, resolve_trusted_url

            self.policy = policy_from_app(app)
            try:
                self.asset_root = resolve_asset_root(app.base_dir, app.frontend_dist)
            except FileNotFoundError as exc:
                self.asset_error = exc
            self.primary_url = resolve_trusted_url(
                app.options.url,
                app.base_dir,
                asset_root=self.asset_root,
                policy=self.policy,
                what="app URL",
            )
            if self.asset_root is None and is_pywing_url(self.primary_url) and self.asset_error is not None:
                raise self.asset_error

        self.runtime: AsyncRuntime | None = None

        if not self.primary_native:
            self.ensure_runtime()

        self.reply_queue: queue.SimpleQueue[tuple[int | None, dict[str, Any]]] = (
            queue.SimpleQueue()
        )

        self.windows: dict[int, dict[str, Any]] = {}

        self.early_events = EarlyEventBuffer()

        self.close_requests = CloseRequestRegistry()

        self.primary_hwnd = 0

        self.env_ready = False

        self.background_destroy_ms = (
            None
            if app.background_destroy_after is None
            else max(1, min(round(app.background_destroy_after * 1000), 0xFFFFFFFE))
        )

        self.quitting = False

        self.menu_id_map: dict[int, MenuItem] = {}

        self.menu_bar_box: dict[str, Any] = {}

        self.tray_menu_model: Menu | None = (
            app.tray.menu if app.tray is not None else None
        )

        self.win_ctrl = Win32WindowController()

        install_window_controller(self.win_ctrl)

        self.win_ctrl.configure(default_url=self.primary_url, default_debug=app.options.debug)

        self.splash_bg, self.splash_fg = splash_colors(app.background_rgb)

        install_menu_controller(
            RuntimeMenuController(
                run_on_ui=lambda fn: self.win_ctrl._call("ui_call", fn=fn),
                apply_checked=self._apply_menu_checked,
                apply_enabled=self._apply_menu_enabled,
                apply_popup=self._apply_popup,
            )
        )

        from pywing.platforms.win.capabilities import create_windows_services
        self.create_windows_services = create_windows_services

        self.services = create_windows_services(
            call_on_ui=lambda fn: self.win_ctrl._call("ui_call", fn=fn),
            resolve_window=self.resolve_window,
        )

        _startup_trace("host-plugins-startup-begin")

        if not app.plugins.startup(
            app=app,
            registry=app.registry,
            base_dir=app.base_dir,
            services=self.services,
        ):
            app.plugins.shutdown()
            if self.runtime is not None:
                self.runtime.stop()
            gdiplus.shutdown(self.gdi_token)
            pythoncom.CoUninitialize()
            return

        _startup_trace("host-plugins-startup-complete")

        EMITTER.set_transport(self.queue_ipc_reply)

        _startup_trace("host-primary-window-begin")

        self.create_window(app.options, primary=True)

        _startup_trace("host-primary-window-complete")

        from pywing.devprotocol import is_dev_mode
        self.is_dev_mode = is_dev_mode

        if is_dev_mode() and self.primary_hwnd:
            from pywing.devprotocol import write_hwnd

            self.project_root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
            write_hwnd(self.project_root, self.primary_hwnd)
        self._initialized = True


    def run(self) -> None:
        try:
            self.run_message_loop()
        finally:
            self.app.plugins.shutdown()
            if self.app.tray is not None and self.primary_hwnd and win32gui.IsWindow(self.primary_hwnd):
                from pywing.platforms.win.tray_icon import remove_tray_icon

                remove_tray_icon(self.primary_hwnd)
            self.win_ctrl.unbind()
            reset_window_controller()
            reset_menu_controller()
            EMITTER.set_transport(None)
            if self.runtime is not None:
                from pywing.ipc import cancel_all_for_app

                cancel_all_for_app(self.app)
                self.runtime.stop()
            self.gdiplus.shutdown(self.gdi_token)
            self.pythoncom.CoUninitialize()


    def bridge_code(self) -> str:
        if self.bridge_js is None:
            from pywing.bridge import bridge_source

            self.bridge_js = bridge_source()
        return self.bridge_js

    def web_policy(self):
        if self.policy is None:
            from pywing.security import policy_from_app

            self.policy = policy_from_app(self.app)
        return self.policy

    def ensure_runtime(self) -> AsyncRuntime:
        if self.runtime is None:
            from pywing.async_runtime import AsyncRuntime

            self.runtime = AsyncRuntime()
            self.runtime.start()
            _startup_trace("host-async-runtime-started")
        return self.runtime
