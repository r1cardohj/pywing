from __future__ import annotations

import logging
import math
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from pywing.commands import CommandRegistry, get_global_registry
from pywing.content import Content, WebView
from pywing.menu import Menu
from pywing.menu_api import install_menu_commands
from pywing.plugins.base import Plugin, PluginManager
from pywing.security import SecurityPolicy, has_url_scheme, require_loopback_dev_url
from pywing.splash import SplashOptions
from pywing.startup_trace import trace as _trace
from pywing.tray import TrayOptions
from pywing.ui.view import NativeView
from pywing.window import WindowOptions, parse_hex_color
from pywing.window_api import install_window_commands

if TYPE_CHECKING:
    from pywing.ipc import IpcRouter

logger = logging.getLogger("pywing")


class App:
    """Application entrypoint backed by native UI content (``NativeView`` by default)."""

    def __init__(
        self,
        *,
        title: str | None = None,
        width: int | None = None,
        height: int | None = None,
        url: str | None = None,
        content: Content | None = None,
        debug: bool = False,
        base_dir: str | Path | None = None,
        registry: CommandRegistry | None = None,
        close_to_tray: bool = False,
        tray: TrayOptions | bool | None = None,
        menu: Menu | None = None,
        splash: SplashOptions | bool | None = True,
        background: str | None = None,
        material: str | None = None,
        background_destroy_after: float | None = None,
        plugins: Sequence[Plugin] | None = None,
    ) -> None:
        _trace("app-init-begin")
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()

        from pywing.project import try_load_project

        project = try_load_project(self.base_dir)
        _trace("app-project-loaded")
        self.project = project
        self.frontend_dist = (
            project.frontend_dist
            if project is not None
            else (self.base_dir / "dist-frontend").resolve()
        )

        resolved_title = (
            title
            if title is not None
            else (project.title if project is not None else "pywing")
        )
        resolved_width = (
            width
            if width is not None
            else (project.width if project is not None else 960)
        )
        resolved_height = (
            height
            if height is not None
            else (project.height if project is not None else 640)
        )

        remote_origins = (
            project.remote_origins if project is not None else ()
        )
        self.security = SecurityPolicy.from_origins(remote_origins)

        if content is not None and url is not None:
            raise ValueError("pass either content= or url=, not both")
        if content is not None and not isinstance(content, (WebView, NativeView)):
            raise TypeError("content must be a WebView or NativeView")
        if content is None and url is None:
            from pywing.ui.elements import Column

            content = NativeView(lambda: Column(width="fill", height="fill"))

        # URL: PYWING_DEV_URL > explicit url=/WebView > toml app.url > default.
        env_url = os.environ.get("PYWING_DEV_URL")
        if isinstance(content, NativeView):
            resolved_url = "about:blank"
        else:
            content_url = content.url if isinstance(content, WebView) else url
            if env_url:
                resolved_url = require_loopback_dev_url(
                    env_url, what="PYWING_DEV_URL"
                )
            elif content_url is not None:
                resolved_url = content_url
            else:
                from pywing.frontend_url import frontend_url

                resolved_url = frontend_url(base_dir=self.base_dir)
            content = WebView(resolved_url)

        if isinstance(content, WebView) and has_url_scheme(resolved_url):
            self.security.require_trusted_url(resolved_url, what="app URL")

        self.content = content
        self.options = WindowOptions(
            title=resolved_title,
            width=resolved_width,
            height=resolved_height,
            url=resolved_url,
            debug=debug,
            close_to_tray=close_to_tray,
            material=(
                material
                if material is not None
                else (project.material if project is not None else None)
            ),
            content=content,
        )
        self.registry = registry or get_global_registry()
        self._router: IpcRouter | None = None
        self._debug = debug
        if tray is True:
            self.tray: TrayOptions | None = TrayOptions(tooltip=resolved_title)
        elif tray is False:
            self.tray = None
        else:
            self.tray = tray
        if self.options.close_to_tray and self.tray is None:
            self.tray = TrayOptions(tooltip=resolved_title)
        self.menu = menu
        # Native splash covers web windows until WebView2 exists; background is
        # also used as the WebView2 default background to avoid a white flash.
        if splash is True:
            self.splash: SplashOptions | None = SplashOptions()
        elif splash is False or splash is None:
            self.splash = None
        else:
            self.splash = splash
        self.background_rgb = parse_hex_color(background) if background else None
        if background_destroy_after is not None:
            background_destroy_after = float(background_destroy_after)
            if (
                not math.isfinite(background_destroy_after)
                or background_destroy_after < 0
            ):
                raise ValueError(
                    "background_destroy_after must be a non-negative finite number"
                )
        self.background_destroy_after = background_destroy_after

        configured_plugins: list[Plugin] = []
        if project is not None and project.plugins:
            from pywing.plugins.config import load_configured_plugins

            configured_plugins = load_configured_plugins(project.plugins)
        self.plugins = PluginManager([*configured_plugins, *(plugins or ())])
        raw_automation = os.environ.get("PYWING_AUTOMATION", "").strip().lower()
        automation_enabled = (
            raw_automation not in {"0", "false", "off", "no"}
            if raw_automation
            else os.environ.get("PYWING_DEV") == "1"
        )
        if automation_enabled:
            from pywing.plugins.automation import AutomationPlugin

            if not any(
                isinstance(p, AutomationPlugin) for p in self.plugins.plugins
            ):
                self.plugins.add(AutomationPlugin())
        _trace("app-init-complete")

    @property
    def router(self) -> IpcRouter:
        if self._router is None:
            from pywing.ipc import IpcRouter

            self._router = IpcRouter(self.registry, debug=self._debug)
        return self._router

    def register_plugin(self, plugin: Plugin) -> None:
        """Add a plugin before ``run()`` (commands are namespaced per plugin)."""
        self.plugins.add(plugin)

    def middleware(self, fn=None):
        """Register a command middleware on this app's registry."""
        return self.registry.middleware(fn)

    def use(self, mw) -> None:
        self.registry.use(mw)

    def prepare(self) -> None:
        """Register built-in and plugin commands (shared by real and mock hosts)."""
        install_window_commands(self.registry)
        install_menu_commands(self.registry)
        self.plugins.install_commands(self.registry)

    def run(self, *, host_factory=None) -> None:
        """Create the platform host and block until the app exits.

        ``host_factory`` is an optional ``(App) -> Host`` override used by
        headless tests (see :class:`pywing.testing.MockRuntime`); the default
        selects the OS backend via :func:`pywing.platforms.create_host`.
        """
        _trace("app-run-begin")
        if (
            host_factory is None
            and sys.platform in {"win32", "darwin"}
            and isinstance(self.content, (NativeView, WebView))
        ):
            if isinstance(self.content, WebView):
                from pywing.host.webview_runner import run_for_current_app
            else:
                from pywing.host.app_runner import run_for_current_app

            run_for_current_app(self)
            return
        self.prepare()
        self._pywing_host_prepared = True
        _trace("app-prepare-complete")

        if host_factory is None:
            from pywing.platforms import create_host

            host_factory = create_host
        host = host_factory(self)
        _trace("app-host-factory-complete")
        host.run()
