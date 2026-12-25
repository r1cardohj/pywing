from __future__ import annotations

import asyncio
import inspect
import json
import logging
import traceback
from collections.abc import Callable
from typing import Any

from pywing.async_runtime import AsyncRuntime
from pywing.commands import CommandRegistry, call_command, run_command
from pywing.typed_ipc import (
    CommandValidationError,
    ResponseValidationError,
    serialize_return,
)

logger = logging.getLogger("pywing.ipc")

ReplyFn = Callable[[dict[str, Any]], None]


class IpcRouter:
    """Routes frontend invoke messages to registered Python commands."""

    def __init__(self, registry: CommandRegistry, *, debug: bool = False) -> None:
        self.registry = registry
        self.debug = bool(debug)

    def _failure(self, msg_id: Any, exc: BaseException) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": msg_id,
            "ok": False,
            "error": str(exc),
        }
        if isinstance(exc, CommandValidationError):
            payload["code"] = "validation_error"
            payload["details"] = {"issues": exc.issues}
        elif isinstance(exc, ResponseValidationError):
            # Like FastAPI response_model errors: surface a generic failure in
            # non-debug mode (issues logged on backend), field details in debug.
            payload["code"] = "response_validation_error"
            payload["error"] = (
                f"{exc}" if self.debug else "command returned an invalid response"
            )
            if self.debug:
                payload["details"] = {"issues": exc.issues}
        if self.debug:
            payload["traceback"] = traceback.format_exc()
        return payload

    def _serialize_for(self, cmd: str, result: Any) -> Any:
        handler = self.registry.get(cmd)
        if handler is None:
            from pywing.typed_ipc import to_wire

            return to_wire(result)
        return serialize_return(handler, result)

    def handle_message(self, raw: str | dict[str, Any]) -> dict[str, Any]:
        """Handle a message synchronously (tests / simple callers).

        Async commands are resolved with ``asyncio.run`` when no loop is running.
        """
        parsed = self._parse_message(raw)
        if isinstance(parsed, dict):
            return parsed

        msg_id, cmd, args = parsed
        try:
            result = call_command(self.registry, cmd, args)
            if inspect.isawaitable(result):
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    result = asyncio.run(_await(result))
                else:
                    raise RuntimeError(
                        f"async command {cmd!r} cannot be resolved on a running "
                        "event loop via handle_message; use dispatch()"
                    )
            return {"id": msg_id, "ok": True, "result": self._serialize_for(cmd, result)}
        except Exception as exc:  # noqa: BLE001 — surface to frontend
            logger.exception("command failed: %s", cmd)
            return self._failure(msg_id, exc)

    def dispatch(
        self,
        raw: str | dict[str, Any],
        *,
        runtime: AsyncRuntime,
        on_done: ReplyFn,
    ) -> None:
        """Run the command on the async runtime; invoke ``on_done`` with the reply."""
        parsed = self._parse_message(raw)
        if isinstance(parsed, dict):
            on_done(parsed)
            return

        msg_id, cmd, args = parsed

        async def _job() -> None:
            try:
                result = await run_command(self.registry, cmd, args)
                on_done({"id": msg_id, "ok": True, "result": self._serialize_for(cmd, result)})
            except Exception as exc:  # noqa: BLE001 — surface to frontend
                logger.exception("command failed: %s", cmd)
                on_done(self._failure(msg_id, exc))

        runtime.submit(_job())

    def _parse_message(
        self, raw: str | dict[str, Any]
    ) -> tuple[Any, str, dict[str, Any]] | dict[str, Any]:
        try:
            message = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError as exc:
            return {"id": None, "ok": False, "error": f"invalid json: {exc}"}

        msg_id = message.get("id")
        cmd = message.get("cmd")
        args = message.get("args") or {}

        if not msg_id or not cmd:
            return {
                "id": msg_id,
                "ok": False,
                "error": "message must include id and cmd",
            }
        if not isinstance(args, dict):
            return {
                "id": msg_id,
                "ok": False,
                "error": "command args must be an object/dict",
            }
        return msg_id, str(cmd), args


async def _await(value: Any) -> Any:
    return await value
