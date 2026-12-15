"""Global keyboard shortcut plugin (Tauri-style register/unregister API)."""

from __future__ import annotations

import logging
import zlib
from collections.abc import Sequence
from typing import Any

from pywing.events import emit
from pywing.platforms.capabilities import GlobalShortcutService, NotSupportedError
from pywing.plugins.base import Plugin, PluginContext

logger = logging.getLogger("pywing.plugins.global_shortcut")

GLOBAL_SHORTCUT_EVENT = "global-shortcut"


def _shortcut_numeric_id(shortcut: str) -> int:
    value = zlib.crc32(shortcut.encode("utf-8")) & 0x7FFFFFFF
    return value or 1


class GlobalShortcutPlugin(Plugin):
    name = "global_shortcut"

    def __init__(
        self,
        shortcuts: Sequence[str] | dict[str, str] | None = None,
    ) -> None:
        super().__init__()
        if shortcuts is None:
            values: list[str] = []
        elif isinstance(shortcuts, dict):
            values = [str(value) for value in shortcuts.values()]
        elif isinstance(shortcuts, (list, tuple)):
            values = [str(value) for value in shortcuts]
        else:
            raise TypeError("shortcuts must be a list of shortcuts or a mapping")
        self._initial: list[str] = []
        for value in values:
            clean = value.strip()
            if clean and clean not in self._initial:
                self._initial.append(clean)
        self._pending: list[str] = list(self._initial)
        self._service: GlobalShortcutService | None = None
        self._registered: dict[str, int] = {}

    def commands(self) -> dict[str, Any]:
        return {
            "register": self.register,
            "unregister": self.unregister,
            "unregister_all": self.unregister_all,
            "is_registered": self.is_registered,
        }

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        service = ctx.services.global_shortcut
        if service is None:
            raise NotSupportedError(
                "global shortcuts are not supported on this platform"
            )
        self._service = service
        return True

    def on_window_ready(self, window_id: int) -> None:
        if not self._pending:
            return
        pending = self._pending
        self._pending = []
        for shortcut in pending:
            try:
                self._register_one(shortcut)
            except Exception:  # noqa: BLE001 — one bad shortcut must not break the window
                logger.exception(
                    "failed to register configured global shortcut %r",
                    shortcut,
                )

    def _require_service(self) -> GlobalShortcutService:
        if self._service is None:
            raise RuntimeError(
                "global shortcut plugin is not started (is App running?)"
            )
        return self._service

    def _find_registered(self, shortcut: str) -> str | None:
        if shortcut in self._registered:
            return shortcut
        lowered = shortcut.lower()
        for existing in self._registered:
            if existing.lower() == lowered:
                return existing
        return None

    def _normalize(self, shortcut: str) -> str:
        value = str(shortcut or "").strip()
        if not value:
            raise ValueError("shortcut must be a non-empty string")
        return value

    def _register_one(self, shortcut: str) -> dict[str, Any]:
        if self._find_registered(shortcut) is not None:
            raise ValueError(f"shortcut already registered: {shortcut!r}")
        service = self._require_service()
        numeric_id = _shortcut_numeric_id(shortcut)
        service.register(
            shortcut,
            shortcut,
            lambda state, sid=shortcut, nid=numeric_id: self._triggered(
                sid, nid, state
            ),
        )
        self._registered[shortcut] = numeric_id
        return {"shortcut": shortcut, "id": numeric_id}

    def _triggered(self, shortcut: str, numeric_id: int, state: str) -> None:
        emit(
            GLOBAL_SHORTCUT_EVENT,
            {
                "shortcut": shortcut,
                "id": numeric_id,
                "state": state,
            },
        )

    def register(self, accelerator: str) -> dict[str, Any]:
        return self._register_one(self._normalize(accelerator))

    def unregister(self, accelerator: str) -> bool:
        value = self._normalize(accelerator)
        existing = self._find_registered(value)
        if existing is None:
            return False
        service = self._require_service()
        removed = bool(service.unregister(existing))
        self._registered.pop(existing, None)
        return removed

    def unregister_all(self) -> None:
        if not self._registered:
            return
        service = self._service
        self._registered.clear()
        if service is not None:
            service.unregister_all()

    def is_registered(self, accelerator: str) -> bool:
        value = str(accelerator or "").strip()
        if not value:
            return False
        return self._find_registered(value) is not None

    def on_shutdown(self) -> None:
        try:
            self.unregister_all()
        except Exception:  # noqa: BLE001 — host shutdown must continue
            logger.exception("failed to unregister global shortcuts")
        self._service = None


def global_shortcut(
    shortcuts: Sequence[str] | dict[str, str] | None = None,
) -> GlobalShortcutPlugin:
    """Create a global shortcut plugin for ``App(plugins=[...])``."""
    return GlobalShortcutPlugin(shortcuts)


__all__ = [
    "GLOBAL_SHORTCUT_EVENT",
    "GlobalShortcutPlugin",
    "global_shortcut",
]
