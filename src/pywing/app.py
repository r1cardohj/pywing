from __future__ import annotations

import concurrent.futures
import logging
import math
import os
import sys
import threading
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path
from typing import Any

from pywing.menu import Menu
from pywing.plugins.base import Plugin, PluginManager
from pywing.splash import SplashOptions
from pywing.startup_trace import trace as _trace
from pywing.tray import TrayOptions
from pywing.ui.view import NativeView
from pywing.window import WindowOptions, parse_hex_color

logger = logging.getLogger("pywing")


class App:
    """Application entrypoint backed by native UI content (``NativeView`` by default)."""

    def __init__(
        self,
        *,
        title: str | None = None,
        width: int | None = None,
        height: int | None = None,
        content: NativeView | None = None,
        debug: bool = False,
        base_dir: str | Path | None = None,
        close_to_tray: bool = False,
        tray: TrayOptions | bool | None = None,
        menu: Menu | None = None,
        splash: SplashOptions | bool | None = True,
        background: str | None = None,
        material: str | None = None,
        background_destroy_after: float | None = None,
        plugins: Sequence[Plugin] | None = None,
        actions: Sequence[Any] | None = None,
    ) -> None:
        _trace("app-init-begin")
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()

        from pywing.project import try_load_project

        project = try_load_project(self.base_dir)
        _trace("app-project-loaded")
        self.project = project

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

        if content is not None and not isinstance(content, NativeView):
            raise TypeError("content must be a NativeView")
        if content is None:
            from pywing.ui.elements import Column

            content = NativeView(lambda: Column(width="fill", height="fill"))


        self.content = content
        action_list = list(actions or ())
        for item in action_list:
            if not (hasattr(item, "trigger") and hasattr(item, "shortcut")):
                raise TypeError("App.actions entries must be Action or Shortcut objects")
        self.actions = action_list
        self._native_session: Any = None
        self._native_session_lock = threading.RLock()
        self.options = WindowOptions(
            title=resolved_title,
            width=resolved_width,
            height=resolved_height,
            debug=debug,
            close_to_tray=close_to_tray,
            material=(
                material
                if material is not None
                else (project.material if project is not None else None)
            ),
            content=content,
        )
        if tray is True:
            self.tray: TrayOptions | None = TrayOptions(tooltip=resolved_title)
        elif tray is False:
            self.tray = None
        else:
            self.tray = tray
        if self.options.close_to_tray and self.tray is None:
            self.tray = TrayOptions(tooltip=resolved_title)
        self.menu = menu
        # Native splash covers the window during startup.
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

    def _attach_native_session(self, session: Any) -> None:
        with self._native_session_lock:
            self._native_session = session

    def _detach_native_session(self, session: Any) -> None:
        with self._native_session_lock:
            if self._native_session is session:
                self._native_session = None

    def _active_native_session(self) -> Any:
        with self._native_session_lock:
            session = self._native_session
        if session is None:
            return None
        stopping = getattr(session, "_stopping", None)
        if stopping is not None and stopping.is_set():
            return None
        return session

    def post(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Run ``fn(*args, **kwargs)`` on the native UI worker loop without blocking.

        Headless apps (no active native session) run ``fn`` inline on the calling
        thread and propagate exceptions. When queued on a running native loop,
        callback exceptions are logged rather than raised into the loop.
        """
        session = self._active_native_session()
        if session is not None:
            session.post_async(lambda: fn(*args, **kwargs))
            return
        fn(*args, **kwargs)

    def invoke(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run ``fn`` on the native UI worker loop and block until its result.

        Inline execution is used when called on the worker thread itself or when
        no native session is active. Remote exceptions propagate to the caller.
        """
        session = self._active_native_session()
        if session is not None:
            return session.post(lambda: fn(*args, **kwargs))
        return fn(*args, **kwargs)

    def run_async(
        self,
        coro: Coroutine[Any, Any, Any] | Callable[[], Coroutine[Any, Any, Any]],
        *,
        on_error: Callable[[BaseException], None] | None = None,
    ) -> concurrent.futures.Future[Any]:
        """Schedule a coroutine (or zero-arg coroutine factory) on shared asyncio.

        Returns a ``concurrent.futures.Future`` supporting ``.result(timeout=...)``
        for blocking callers. Exceptions are logged unless retrieved via result.
        """
        from pywing.ui.async_bridge import run_coroutine

        return run_coroutine(coro, on_error=on_error)

    def call_later(
        self,
        delay: float,
        callback: Callable[[], Any],
        *,
        repeat: bool = False,
    ) -> Any:
        """Create and start a ``pywing.ui.Timer`` firing on this App's UI thread."""
        from pywing.ui.timer import Timer

        timer = Timer(delay, callback, repeat=repeat, post=self.post)
        timer.start()
        return timer

    def prepare(self) -> None:
        """Lifecycle hook run before host startup; native apps need no setup."""

    def register_plugin(self, plugin: Plugin) -> None:
        """Add a plugin before ``run()`` starts the application."""
        self.plugins.add(plugin)

    def run(self, *, host_factory=None) -> None:
        """Create the platform host and block until the app exits.

        ``host_factory`` is an optional ``(App) -> Host`` override; the default
        selects the OS native host.
        """
        _trace("app-run-begin")
        if host_factory is None and sys.platform in {"win32", "darwin"}:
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
