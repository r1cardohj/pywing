"""Counter plugin package used by the package-plugin-demo example."""

from __future__ import annotations

from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin, PluginContext


class CounterPlugin(Plugin):
    name = "counter"

    def __init__(self, start: int = 0, step: int = 1) -> None:
        super().__init__()
        self._start = int(start)
        self._step = int(step)
        self._count = self._start

    def commands(self) -> dict[str, Any]:
        return {
            "increment": self.increment,
            "get_count": self.get_count,
            "reset": self.reset,
        }

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def _snapshot(self) -> dict[str, Any]:
        return {"count": self._count, "start": self._start, "step": self._step}

    def _changed(self) -> dict[str, Any]:
        snapshot = self._snapshot()
        emit("counter-changed", snapshot)
        return snapshot

    def increment(self, step: int | None = None) -> dict[str, Any]:
        delta = self._step if step is None else int(step)
        self._count += delta
        return self._changed()

    def get_count(self) -> dict[str, Any]:
        return self._snapshot()

    def reset(self) -> dict[str, Any]:
        self._count = self._start
        return self._changed()


def create(start: int = 0, step: int = 1) -> Plugin:
    """Factory registered by the pywing.plugins entry point."""
    return CounterPlugin(start=start, step=step)
