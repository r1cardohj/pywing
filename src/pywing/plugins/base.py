"""Thin, Tauri-inspired plugin contract (no dynamic discovery or ACL)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pywing.commands import CommandRegistry
from pywing.platforms.capabilities import PlatformServices

if TYPE_CHECKING:
    from pywing.app import App

logger = logging.getLogger("pywing.plugins")

# Internal invoke command returning registered plugin names (for the bridge).
PLUGIN_LIST_COMMAND = "__pywing_plugins"


@dataclass
class PluginContext:
    """Platform-neutral context passed to plugin lifecycle hooks."""

    app: App
    registry: CommandRegistry
    base_dir: Path
    services: PlatformServices


class Plugin:
    """Base class for plugins. Hooks are optional; commands are namespaced."""

    name: str = ""

    def __init__(self) -> None:
        self._services: PlatformServices | None = None

    @property
    def services(self) -> PlatformServices:
        if self._services is None:
            raise RuntimeError("plugin is not started (is App running?)")
        return self._services

    def commands(self) -> dict[str, Callable[..., Any]]:
        """Short command name -> callable; registered as plugin:<name>|<cmd>."""
        return {}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        """Called before the primary window is created.

        Return ``False`` to abort startup cleanly without showing a window.
        """
        self._services = ctx.services
        return True

    def on_window_ready(self, window_id: int) -> None:
        """Called once a window's webview is attached and bridge injected."""

    def on_shutdown(self) -> None:
        """Called when the host event loop exits."""


class PluginManager:
    """Owns plugin registration, command namespacing and lifecycle hooks."""

    def __init__(self, plugins: Iterable[Plugin] | None = None) -> None:
        self._plugins: list[Plugin] = []
        self._started: list[Plugin] = []
        self._installed = False
        self._shutdown_done = False
        for plugin in plugins or ():
            self.add(plugin)

    @property
    def plugins(self) -> tuple[Plugin, ...]:
        return tuple(self._plugins)

    def add(self, plugin: Plugin) -> None:
        if self._installed:
            raise RuntimeError("cannot register plugins after App.run() started")
        name = getattr(plugin, "name", "")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("plugin name must be a non-empty string")
        if ":" in name or "|" in name:
            raise ValueError(f"plugin name must not contain ':' or '|': {name!r}")
        if any(existing.name == name for existing in self._plugins):
            raise ValueError(f"plugin already registered: {name!r}")
        self._plugins.append(plugin)

    def install_commands(self, registry: CommandRegistry) -> None:
        """Register each plugin's commands under ``plugin:<name>|<cmd>``."""
        for plugin in self._plugins:
            for short_name, handler in plugin.commands().items():
                if not isinstance(short_name, str) or not short_name:
                    raise ValueError(
                        f"plugin {plugin.name!r} returned an invalid command name"
                    )
                full_name = f"plugin:{plugin.name}|{short_name}"
                registry.register(full_name, handler)
        if registry.get(PLUGIN_LIST_COMMAND) is None:
            registry.register(
                PLUGIN_LIST_COMMAND,
                lambda: [plugin.name for plugin in self._plugins],
            )
        self._installed = True

    def startup(
        self,
        *,
        app: App,
        registry: CommandRegistry,
        base_dir: Path,
        services: PlatformServices,
    ) -> bool:
        """Run on_startup hooks; returns False when a plugin aborts startup."""
        self._shutdown_done = False
        self._started = []
        ctx = PluginContext(
            app=app, registry=registry, base_dir=base_dir, services=services
        )
        for plugin in self._plugins:
            self._started.append(plugin)
            if plugin.on_startup(ctx) is False:
                return False
        return True

    def window_ready(self, window_id: int) -> None:
        for plugin in self._plugins:
            try:
                plugin.on_window_ready(window_id)
            except Exception:  # noqa: BLE001 — one plugin must not break a window
                logger.exception("plugin %s on_window_ready failed", plugin.name)

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        for plugin in reversed(self._started):
            try:
                plugin.on_shutdown()
            except Exception:  # noqa: BLE001 — always run remaining cleanups
                logger.exception("plugin %s on_shutdown failed", plugin.name)


__all__: Sequence[str] = ["Plugin", "PluginContext", "PluginManager"]
