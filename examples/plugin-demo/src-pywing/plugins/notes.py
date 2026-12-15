"""A small local pywing plugin: an in-memory note list with change events."""

from __future__ import annotations

from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin, PluginContext


class NotesPlugin(Plugin):
    name = "notes"

    def __init__(self) -> None:
        super().__init__()
        self._notes: list[str] = []

    def commands(self) -> dict[str, Any]:
        return {
            "add_note": self.add_note,
            "list_notes": self.list_notes,
            "clear_notes": self.clear_notes,
        }

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def _snapshot(self) -> dict[str, Any]:
        return {"notes": list(self._notes), "count": len(self._notes)}

    def _changed(self) -> dict[str, Any]:
        payload = self._snapshot()
        emit("notes-changed", payload)
        return payload

    def add_note(self, text: str = "") -> dict[str, Any]:
        note = str(text).strip()
        if not note:
            raise ValueError("note text must not be empty")
        self._notes.append(note)
        return self._changed()

    def list_notes(self) -> dict[str, Any]:
        return self._snapshot()

    def clear_notes(self) -> dict[str, Any]:
        self._notes.clear()
        return self._changed()


def create() -> Plugin:
    """Factory registered in pywing.toml under [plugins.notes]."""
    return NotesPlugin()
