"""pywing plugin package: counter."""

from __future__ import annotations

from typing import Any

from pywing.plugins.base import Plugin, PluginContext


class CounterPlugin(Plugin):
    name = "counter"

    def commands(self) -> dict[str, Any]:
        return {"ping": self.ping}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def ping(self, value: str = "") -> str:
        """Example command; call from JS via plugin:counter|ping."""
        return f"pong:{value}" if value else "pong"


def create() -> Plugin:
    """Factory registered by the pywing.plugins entry point."""
    return CounterPlugin()
