"""System clipboard plugin (plain text)."""

from __future__ import annotations

from typing import Any

from pywing.platforms.capabilities import ClipboardService, NotSupportedError
from pywing.plugins.base import Plugin


class ClipboardPlugin(Plugin):
    name = "clipboard"

    def commands(self) -> dict[str, Any]:
        return {"read_text": self.read_text, "write_text": self.write_text}

    def _service(self) -> ClipboardService:
        service = self.services.clipboard
        if service is None:
            raise NotSupportedError("clipboard is not supported on this platform")
        return service

    def read_text(self) -> str:
        return str(self._service().read_text() or "")

    def write_text(self, text: str = "") -> None:
        self._service().write_text("" if text is None else str(text))


def clipboard() -> ClipboardPlugin:
    """Create a clipboard plugin instance for ``App(plugins=[...])``."""
    return ClipboardPlugin()
