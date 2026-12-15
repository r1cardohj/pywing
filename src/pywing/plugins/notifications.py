"""System notification plugin."""

from __future__ import annotations

from typing import Any

from pywing.platforms.capabilities import NotificationService, NotSupportedError
from pywing.plugins.base import Plugin


class NotificationPlugin(Plugin):
    name = "notifications"

    def commands(self) -> dict[str, Any]:
        return {"send": self.send}

    def _service(self) -> NotificationService:
        service = self.services.notifications
        if service is None:
            raise NotSupportedError("notifications are not supported on this platform")
        return service

    def send(self, title: str = "", body: str = "") -> None:
        self._service().send(
            "" if title is None else str(title),
            "" if body is None else str(body),
        )


def notifications() -> NotificationPlugin:
    """Create a notification plugin instance for ``App(plugins=[...])``."""
    return NotificationPlugin()
