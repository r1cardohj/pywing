"""Single-instance plugin: secondary launches forward args to the primary."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from pywing.events import emit
from pywing.platforms.capabilities import NotSupportedError, SingleInstanceService
from pywing.plugins.base import Plugin, PluginContext

logger = logging.getLogger("pywing.plugins.single_instance")

SecondInstanceCallback = Callable[[list[str], str], None]


class SingleInstancePlugin(Plugin):
    name = "single_instance"

    def __init__(
        self,
        app_id: str | None = None,
        on_second_instance: SecondInstanceCallback | None = None,
        *,
        activate: bool = True,
    ) -> None:
        super().__init__()
        self._app_id = app_id
        self._on_second_instance = on_second_instance
        self._activate = bool(activate)
        self._service: SingleInstanceService | None = None
        self.app_id: str = app_id or ""

    def _resolve_app_id(self, ctx: PluginContext) -> str:
        if self._app_id:
            return self._app_id
        raw = ""
        try:
            from pywing.project import try_load_project

            project = try_load_project(ctx.base_dir)
            if project is not None:
                raw = project.name
        except Exception:  # noqa: BLE001 — derive from title as a fallback
            raw = ""
        if not raw:
            raw = str(getattr(ctx.app.options, "title", "") or ctx.base_dir.name)
        sanitized = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-")
        return sanitized or "pywing-app"

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        self.app_id = self._resolve_app_id(ctx)
        service = ctx.services.single_instance
        if service is None:
            raise NotSupportedError("single instance is not supported on this platform")
        self._service = service
        try:
            return bool(service.acquire(self.app_id, self._handle_second_instance))
        except Exception:
            self._service = None
            raise

    def _handle_second_instance(self, payload: dict[str, Any]) -> None:
        data = {
            "args": list(payload.get("args") or []),
            "cwd": str(payload.get("cwd") or ""),
        }
        emit("second-instance", data)
        if self._activate:
            try:
                from pywing.window_api import get_window

                get_window().show()
            except Exception:  # noqa: BLE001 — window may already be closing
                logger.debug("could not activate the primary window", exc_info=True)
        callback = self._on_second_instance
        if callback is not None:
            try:
                callback(data["args"], data["cwd"])
            except Exception:  # noqa: BLE001 — user callback must not kill the server
                logger.exception("on_second_instance callback failed")

    def on_shutdown(self) -> None:
        service = self._service
        self._service = None
        if service is not None:
            try:
                service.release()
            except Exception:  # noqa: BLE001
                logger.exception("failed to release single-instance lock")


def single_instance(
    app_id: str | None = None,
    on_second_instance: SecondInstanceCallback | None = None,
    *,
    activate: bool = True,
) -> SingleInstancePlugin:
    """Create a single-instance plugin for ``App(plugins=[...])``."""
    return SingleInstancePlugin(
        app_id, on_second_instance, activate=activate
    )
