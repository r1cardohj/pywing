"""Flask-style command context and cooperative cancellation primitives."""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import cast


class CommandCancelledError(Exception):
    """Raised when a command's cancellation token has been cancelled."""


class CancellationToken:
    """Thread-safe cancellation signal for long-running command work."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], None]] = []

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            callbacks = list(self._callbacks)
            self._callbacks.clear()
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled:
            raise CommandCancelledError("command cancelled")

    async def wait_cancelled(self) -> None:
        import asyncio

        while not self.is_cancelled:
            await asyncio.sleep(0.05)

    def _on_cancel(self, callback: Callable[[], None]) -> None:
        with self._lock:
            if not self._event.is_set():
                self._callbacks.append(callback)
                return
        callback()


@dataclass
class CommandContext:
    """Per-invocation context available through ``current_command_ctx``."""

    cancellation_token: CancellationToken
    window_id: int | None = None
    call_id: str | None = None
    metadata: dict[str, object] = field(default_factory=dict, repr=False)

    @property
    def cancelled(self) -> bool:
        return self.cancellation_token.is_cancelled

    def cancel(self) -> None:
        self.cancellation_token.cancel()

    def raise_if_cancelled(self) -> None:
        self.cancellation_token.raise_if_cancelled()

    async def wait_cancelled(self) -> None:
        await self.cancellation_token.wait_cancelled()


_CURRENT_COMMAND_CTX: ContextVar[CommandContext | None] = ContextVar(
    "pywing_current_command_ctx", default=None
)


class _CurrentCommandContextProxy:
    def _target(self) -> CommandContext:
        ctx = _CURRENT_COMMAND_CTX.get()
        if ctx is None:
            raise RuntimeError(
                "current_command_ctx is only available while handling an IPC command"
            )
        return ctx

    def __getattr__(self, name: str):
        return getattr(self._target(), name)

    def __repr__(self) -> str:
        try:
            return repr(self._target())
        except RuntimeError:
            return "<current_command_ctx (unbound)>"


current_command_ctx: CommandContext = cast(
    CommandContext, _CurrentCommandContextProxy()
)


def _activate_command_context(ctx: CommandContext):
    return _CURRENT_COMMAND_CTX.set(ctx)


def _reset_command_context(token) -> None:
    _CURRENT_COMMAND_CTX.reset(token)


__all__ = [
    "CancellationToken",
    "CommandCancelledError",
    "CommandContext",
    "current_command_ctx",
]
