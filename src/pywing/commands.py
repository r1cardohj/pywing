from __future__ import annotations

import contextvars
import inspect
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from pywing.command_context import (
    CancellationToken,
    CommandContext,
    _activate_command_context,
    _reset_command_context,
)
from pywing.type_rules import prepare_type_hints
from pywing.typed_ipc import convert_arguments

CommandHandler = Callable[..., Any]
NextCall = Callable[[], Awaitable[Any]]
Middleware = Callable[[NextCall], Any]
_F = TypeVar("_F", bound=Callable[..., Any])


class CommandNotFoundError(LookupError):
    """Raised when an invoke command is not registered."""


class CommandRegistry:
    """Stores named Python callables exposed to the frontend via invoke."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandHandler] = {}
        self._middleware: list[Middleware] = []

    def register(self, name: str, handler: CommandHandler) -> None:
        if name in self._commands:
            raise ValueError(f"command already registered: {name}")
        self._commands[name] = handler

    def get(self, name: str) -> CommandHandler | None:
        return self._commands.get(name)

    def names(self) -> list[str]:
        return sorted(self._commands)

    def middleware(self, fn: _F | None = None):
        """Register or decorate a middleware ``(next_call) -> result|awaitable``."""
        def decorator(mw: Middleware) -> Middleware:
            if not callable(mw):
                raise TypeError("middleware must be callable")
            self._middleware.append(mw)
            return mw

        if fn is None:
            return decorator
        return decorator(fn)

    def use(self, mw: Middleware) -> None:
        self.middleware(mw)


_GLOBAL_REGISTRY = CommandRegistry()


def command(func: CommandHandler | None = None, *, name: str | None = None):
    """Decorator that registers a function as an invoke command.

    Sync and ``async def`` handlers are both supported. Returning an async
    generator (an annotated ``AsyncIterator``/``AsyncIterable``) exposes a
    typed, cancellable stream to generated clients.
    """

    current_frame = inspect.currentframe()
    frame = current_frame.f_back if current_frame is not None else None
    localns = dict(frame.f_locals) if frame is not None else {}

    def decorator(fn: CommandHandler) -> CommandHandler:
        prepare_type_hints(fn, localns=localns)
        cmd_name = name or getattr(fn, "__name__", type(fn).__name__)
        _GLOBAL_REGISTRY.register(cmd_name, fn)
        return fn

    if func is not None:
        return decorator(func)
    return decorator


def middleware(fn: _F | None = None):
    """Register middleware on the global registry, usable as ``@middleware``."""
    return _GLOBAL_REGISTRY.middleware(fn)


def get_global_registry() -> CommandRegistry:
    return _GLOBAL_REGISTRY


def prepare_command(
    registry: CommandRegistry,
    name: str,
    args: dict[str, Any] | None,
) -> tuple[CommandHandler, tuple[Any, ...], dict[str, Any]]:
    """Bind frontend args to a handler. Returns ``(handler, args, kwargs)``."""
    handler = registry.get(name)
    if handler is None:
        if name.startswith("plugin:") and "|" in name:
            plugin_name = name[len("plugin:") :].split("|", 1)[0]
            if plugin_name:
                raise CommandNotFoundError(
                    f'plugin "{plugin_name}" is not installed'
                )
        raise KeyError(f"unknown command: {name}")

    payload = args or {}
    if not isinstance(payload, dict):
        raise TypeError("command args must be an object/dict")

    signature = inspect.signature(handler)
    kwargs: dict[str, Any] = {}
    positional: list[Any] = []

    for param in signature.parameters.values():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if param.name in payload:
            kwargs[param.name] = payload[param.name]

    try:
        bound = signature.bind_partial(*positional, **kwargs)
        missing = [
            p.name
            for p in signature.parameters.values()
            if p.default is inspect.Parameter.empty
            and p.kind
            not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
            and p.name not in bound.arguments
        ]
        if missing and len(missing) == 1 and payload and missing[0] not in payload:
            bound.arguments[missing[0]] = payload
        bound.apply_defaults()
        bound.arguments.update(convert_arguments(handler, dict(bound.arguments)))
        return handler, bound.args, bound.kwargs
    except TypeError:
        return handler, (), dict(payload)


def call_command(
    registry: CommandRegistry,
    name: str,
    args: dict[str, Any] | None,
) -> Any:
    """Invoke a command and return its result (may be an awaitable)."""
    handler, positional, kwargs = prepare_command(registry, name, args)
    return handler(*positional, **kwargs)


async def run_command(
    registry: CommandRegistry,
    name: str,
    args: dict[str, Any] | None,
    *,
    context: CommandContext | None = None,
) -> Any:
    effective_context = context or CommandContext(cancellation_token=CancellationToken())
    token = _activate_command_context(effective_context)
    try:
        return await _run_command_inner(registry, name, args, context=effective_context)
    finally:
        _reset_command_context(token)


async def _run_command_inner(
    registry: CommandRegistry,
    name: str,
    args: dict[str, Any] | None,
    *,
    context: CommandContext | None = None,
) -> Any:
    """Run a command and its middleware without blocking on sync work."""
    handler, positional, kwargs = prepare_command(registry, name, args)
    assert context is not None
    middleware_chain = tuple(registry._middleware)

    async def terminal() -> Any:
        if context is not None:
            context.raise_if_cancelled()
        if inspect.iscoroutinefunction(handler):
            result = await handler(*positional, **kwargs)
        else:
            call_context = contextvars.copy_context()

            def _call() -> Any:
                return call_context.run(handler, *positional, **kwargs)

            import asyncio

            result = await asyncio.get_running_loop().run_in_executor(None, _call)
        if context is not None:
            context.raise_if_cancelled()
        if inspect.isawaitable(result):
            result = await result
        return result

    call_next = terminal
    for mw in reversed(middleware_chain):
        call_next = _wrap_middleware(mw, call_next)
    return await call_next()


def _wrap_middleware(mw: Middleware, next_call: NextCall) -> NextCall:
    next_called = False

    async def next_once() -> Any:
        nonlocal next_called
        if next_called:
            raise RuntimeError("middleware next_call may only be called once")
        next_called = True
        return await next_call()

    async def wrapped() -> Any:
        result = mw(next_once)
        if inspect.isawaitable(result):
            return await result
        return result

    return wrapped
