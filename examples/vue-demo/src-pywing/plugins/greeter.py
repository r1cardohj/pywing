"""Greeter plugin used by the Vue and React examples."""

from __future__ import annotations

from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin, PluginContext


class GreeterPlugin(Plugin):
    name = "greeter"

    def commands(self) -> dict[str, Any]:
        return {"greet": self.greet}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def greet(self, name: str = "world") -> str:
        who = str(name).strip() or "world"
        message = f"Hello, {who}!"
        emit("greeted", {"name": who, "message": message})
        return message


def create() -> Plugin:
    """Factory registered in pywing.toml under [plugins.greeter]."""
    return GreeterPlugin()
