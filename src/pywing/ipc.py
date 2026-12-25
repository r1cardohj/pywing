from __future__ import annotations

import asyncio
import inspect
import json
import logging
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

from pywing.async_runtime import AsyncRuntime
from pywing.command_context import (
    CommandCancelledError,
    CommandContext,
    _activate_command_context,
    _reset_command_context,
)
from pywing.commands import CommandRegistry, run_command
from pywing.typed_ipc import (
    CommandValidationError,
    ResponseValidationError,
    serialize_return,
    serialize_stream_item,
)

logger = logging.getLogger("pywing.ipc")

ReplyFn = Callable[[dict[str, Any]], None]
DEFAULT_STREAM_CREDITS = 32
CALLER_WINDOW_FIELD = "_pywing_caller_window"


def tag_caller_window(message: Any, window: int) -> Any:
    """Attach host-authenticated caller window metadata for router dispatch."""
    if isinstance(message, dict):
        tagged = dict(message)
        tagged[CALLER_WINDOW_FIELD] = window
        return tagged
    return message


def cancel_window_for_app(app: Any, window: int) -> None:
    router = getattr(app, "router", None)
    method = getattr(router, "cancel_window", None)
    if callable(method):
        method(window)


def cancel_all_for_app(app: Any) -> None:
    router = getattr(app, "router", None)
    method = getattr(router, "cancel_all", None)
    if callable(method):
        method()


@dataclass
class _ActiveCall:
    key: str
    msg_id: Any
    context: CommandContext
    stream: bool
    on_done: ReplyFn
    window_id: int | None
    flow: _StreamFlow | None = None
    future: Future[Any] | None = None
    locally_cancelled: bool = False


class _StreamFlow:
    """Bounded credit window; producers send only when credit is available."""

    def __init__(self, credits: int) -> None:
        self._credits = credits
        self._lock = threading.Lock()

    def add(self, count: int) -> None:
        if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
            return
        with self._lock:
            self._credits = min(4096, self._credits + count)

    async def acquire(self, context: CommandContext) -> None:
        while True:
            context.raise_if_cancelled()
            with self._lock:
                if self._credits > 0:
                    self._credits -= 1
                    return
            await asyncio.sleep(0.01)


class IpcRouter:
    """Routes frontend invoke messages to registered Python commands."""

    def __init__(self, registry: CommandRegistry, *, debug: bool = False) -> None:
        self.registry = registry
        self.debug = bool(debug)
        self._active: dict[str, _ActiveCall] = {}
        self._lock = threading.Lock()

    def _failure(self, msg_id: Any, exc: BaseException) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": msg_id,
            "ok": False,
            "error": str(exc),
        }
        if isinstance(exc, CommandCancelledError):
            payload["code"] = "cancelled"
        elif isinstance(exc, CommandValidationError):
            payload["code"] = "validation_error"
            payload["details"] = {"issues": exc.issues}
        elif isinstance(exc, ResponseValidationError):
            payload["code"] = "response_validation_error"
            payload["error"] = (
                f"{exc}" if self.debug else "command returned an invalid response"
            )
            if self.debug:
                payload["details"] = {"issues": exc.issues}
        if self.debug and not isinstance(exc, CommandCancelledError):
            payload["traceback"] = traceback.format_exc()
        return payload

    def _serialize_for(self, cmd: str, result: Any) -> Any:
        handler = self.registry.get(cmd)
        if handler is None:
            from pywing.typed_ipc import to_wire

            return to_wire(result)
        return serialize_return(handler, result)

    def handle_message(self, raw: str | dict[str, Any]) -> dict[str, Any]:
        """Handle a non-stream message synchronously (tests / simple callers)."""
        parsed = self._parse_message(raw)
        if isinstance(parsed, dict):
            return parsed

        msg_id, cmd, args = parsed

        async def _invoke() -> Any:
            context = CommandContext(cancellation_token=self._new_token(), call_id=str(msg_id))
            ctx_token = _activate_command_context(context)
            try:
                return await run_command(self.registry, cmd, args, context=context)
            finally:
                _reset_command_context(ctx_token)

        try:
            coro = _invoke()
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                result = asyncio.run(coro)
            else:
                coro.close()
                raise RuntimeError(
                    f"command {cmd!r} cannot be resolved on a running "
                    "event loop via handle_message; use dispatch()"
                )
            return {"id": msg_id, "ok": True, "result": self._serialize_for(cmd, result)}
        except Exception as exc:  # noqa: BLE001 — surface to frontend
            if not isinstance(exc, CommandCancelledError):
                logger.exception("command failed: %s", cmd)
            return self._failure(msg_id, exc)

    def dispatch(
        self,
        raw: str | dict[str, Any],
        *,
        runtime: AsyncRuntime,
        on_done: ReplyFn,
        window: int | None = None,
    ) -> None:
        """Run a command asynchronously, or apply a stream/cancellation control."""
        try:
            message = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError as exc:
            on_done({"id": None, "ok": False, "error": f"invalid json: {exc}"})
            return
        if not isinstance(message, dict):
            on_done({"id": None, "ok": False, "error": "IPC message must be an object"})
            return
        tagged_window = message.get(CALLER_WINDOW_FIELD)
        if window is None and isinstance(tagged_window, int) and not isinstance(tagged_window, bool):
            window = tagged_window

        message_type = message.get("type")
        if message_type == "pywing.cancel":
            with self._lock:
                active = self._active.get(str(message.get("id")))
            if window is not None and (active is None or active.window_id != window):
                return
            self.cancel(message.get("id"))
            return
        if message_type == "pywing.stream.credit":
            msg_id = message.get("id")
            with self._lock:
                active = self._active.get(str(msg_id))
            if window is not None and (active is None or active.window_id != window):
                return
            if active is not None and active.flow is not None and active.stream:
                active.flow.add(message.get("count", 1))
            return

        parsed = self._parse_message(message)
        if isinstance(parsed, dict):
            on_done(parsed)
            return

        msg_id, cmd, args = parsed
        stream = message.get("stream", False)
        if not isinstance(stream, bool):
            on_done({"id": msg_id, "ok": False, "error": "stream must be a boolean"})
            return
        credits = message.get("stream_credits", DEFAULT_STREAM_CREDITS)
        if (
            isinstance(credits, bool)
            or not isinstance(credits, int)
            or not 0 <= credits <= 4096
        ):
            on_done({"id": msg_id, "ok": False, "error": "invalid stream_credits"})
            return
        key = str(msg_id)
        context = CommandContext(
            cancellation_token=self._new_token(),
            window_id=window,
            call_id=key,
        )
        active = _ActiveCall(
            key=key,
            msg_id=msg_id,
            context=context,
            stream=stream,
            on_done=on_done,
            window_id=window,
            flow=_StreamFlow(credits) if stream else None,
        )
        with self._lock:
            if key in self._active:
                on_done(
                    self._failure_with_code(msg_id, "invocation id is already active", "duplicate_id")
                )
                return
            self._active[key] = active

        future = runtime.submit(self._run_active(active, cmd, args))
        with self._lock:
            active.future = future
            still_active = self._active.get(key) is active
        if not still_active and context.cancelled:
            future.cancel()

    def cancel(self, msg_id: Any) -> bool:
        """Cancel an active invocation without raising when it already finished."""
        with self._lock:
            active = self._active.pop(str(msg_id), None)
            if active is None:
                return False
            active.locally_cancelled = True
        active.context.cancel()
        if active.future is not None:
            active.future.cancel()
        return True

    def cancel_window(self, window: int) -> int:
        with self._lock:
            ids = [
                key
                for key, active in self._active.items()
                if active.window_id == window
            ]
        cancelled = 0
        for key in ids:
            if self.cancel(key):
                cancelled += 1
        return cancelled

    def cancel_all(self) -> None:
        with self._lock:
            ids = list(self._active)
        for key in ids:
            self.cancel(key)

    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    @staticmethod
    def _new_token():
        from pywing.command_context import CancellationToken

        return CancellationToken()

    @staticmethod
    def _failure_with_code(msg_id: Any, error: str, code: str) -> dict[str, Any]:
        return {"id": msg_id, "ok": False, "error": error, "code": code}

    async def _run_active(
        self, active: _ActiveCall, cmd: str, args: dict[str, Any]
    ) -> None:
        ctx_token = _activate_command_context(active.context)
        try:
            result = await run_command(
                self.registry, cmd, args, context=active.context
            )
            if active.stream:
                await self._run_stream(active, result, cmd)
            else:
                if inspect.isasyncgen(result) or hasattr(result, "__anext__"):
                    raise TypeError(
                        "command returned an async iterator; call it with invokeStream()"
                    )
                self._complete(active, {"id": active.msg_id, "ok": True, "result": self._serialize_for(cmd, result)})
        except asyncio.CancelledError:
            if not active.locally_cancelled:
                self._complete_stream_or_error(
                    active, CommandCancelledError("command cancelled")
                )
        except CommandCancelledError as exc:
            if not active.locally_cancelled:
                self._complete_stream_or_error(active, exc)
        except Exception as exc:  # noqa: BLE001 — surface to frontend
            if not isinstance(exc, (CommandValidationError, ResponseValidationError)):
                logger.exception("command failed: %s", cmd)
            self._complete_stream_or_error(active, exc)
        finally:
            _reset_command_context(ctx_token)
            with self._lock:
                if self._active.get(active.key) is active:
                    del self._active[active.key]

    async def _run_stream(self, active: _ActiveCall, result: Any, cmd: str) -> None:
        if not hasattr(result, "__anext__"):
            raise TypeError(
                "stream invocation requires an async generator or async iterator"
            )
        cmd_handler = self.registry.get(cmd)
        assert cmd_handler is not None
        flow = active.flow
        assert flow is not None
        try:
            while True:
                try:
                    item = await result.__anext__()
                except StopAsyncIteration:
                    active.on_done(self._stream_message(active, "end"))
                    return
                await flow.acquire(active.context)
                active.context.raise_if_cancelled()
                payload = serialize_stream_item(cmd_handler, item)
                active.on_done(
                    self._stream_message(active, "next", value=payload)
                )
        finally:
            aclose = getattr(result, "aclose", None)
            if callable(aclose):
                try:
                    await aclose()
                except BaseException:
                    pass

    def _complete(self, active: _ActiveCall, message: dict[str, Any]) -> None:
        if not active.locally_cancelled:
            active.on_done(message)

    def _complete_stream_or_error(self, active: _ActiveCall, exc: BaseException) -> None:
        if active.locally_cancelled:
            return
        if active.stream:
            failure = self._failure(active.msg_id, exc)
            failure.pop("id", None)
            failure.pop("ok", None)
            active.on_done(
                {
                    **failure,
                    "type": "pywing.stream",
                    "id": active.msg_id,
                    "event": "error",
                }
            )
        else:
            self._complete(active, self._failure(active.msg_id, exc))

    @staticmethod
    def _stream_message(active: _ActiveCall, event: str, **extra: Any) -> dict[str, Any]:
        return {
            "type": "pywing.stream",
            "id": active.msg_id,
            "event": event,
            **extra,
        }

    def _parse_message(
        self, raw: str | dict[str, Any]
    ) -> tuple[Any, str, dict[str, Any]] | dict[str, Any]:
        try:
            message = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError as exc:
            return {"id": None, "ok": False, "error": f"invalid json: {exc}"}
        if not isinstance(message, dict):
            return {"id": None, "ok": False, "error": "IPC message must be an object"}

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
