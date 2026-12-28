"""Testing helpers: real-window E2E via ``launch`` and headless ``MockRuntime``.

Use :func:`pywing.testing.launch` to run a real pywing app in its own process
and drive its WebView or native UI via the automation bridge (see ``pywing/e2e.py``).

``MockRuntime`` below is a headless mock host for unit and integration tests
(no real webview).

Mirrors the production IPC path used by platform hosts:

- ``IpcRouter.dispatch`` + ``AsyncRuntime`` for ``invoke``
- ``EMITTER`` transport for ``emit`` / streamed progress events

Typical usage::

    from pywing.commands import CommandRegistry
    from pywing.events import emit
    from pywing.testing import MockRuntime

    registry = CommandRegistry()

    def greet(name: str = "world") -> str:
        return f"Hello, {name}!"

    async def stream_greet(name: str = "world", steps: int = 3) -> str:
        for i in range(1, steps + 1):
            emit("greet-progress", {"step": i, "total": steps})
        return f"streamed {steps}"

    registry.register("greet", greet)
    registry.register("stream_greet", stream_greet)

    with MockRuntime(registry) as runtime:
        assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada!"
        result = runtime.invoke("stream_greet", {"name": "Ada", "steps": 3})
        assert result == "streamed 3"
        assert [e["payload"]["step"] for e in runtime.events] == [1, 2, 3]
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pywing.async_runtime import AsyncRuntime
from pywing.commands import CommandRegistry
from pywing.e2e import E2ESession, E2ETimeoutError, launch
from pywing.events import EMITTER
from pywing.ipc import IpcRouter

if TYPE_CHECKING:
    from pywing.app import App
    from pywing.platforms.base import Host


class InvokeError(RuntimeError):
    """Raised by :meth:`MockRuntime.invoke` when the IPC reply has ``ok=False``."""

    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply = reply
        message = reply.get("error") or "invoke failed"
        super().__init__(message)


class MockRuntime:
    """Tauri-like mock runtime: real command/IPC + events, no webview.

    Use as a context manager (or call :meth:`start` / :meth:`stop`) so the
    async loop and event transport are cleaned up between tests.
    """

    def __init__(
        self,
        registry: CommandRegistry | None = None,
        *,
        app: App | None = None,
        prepare_app: bool = True,
        window_id: int = 1,
    ) -> None:
        if app is not None and registry is not None and app.registry is not registry:
            raise ValueError("pass either app= or registry=, not conflicting values")
        if app is not None:
            self.app = app
            self.registry = app.registry
            self.router = app.router
        else:
            self.app = None
            self.registry = registry if registry is not None else CommandRegistry()
            self.router = IpcRouter(self.registry)
        self.window_id = int(window_id)
        self.runtime = AsyncRuntime()
        self._prepare_app = prepare_app
        self._id_counter = itertools.count(1)
        self._events: list[dict[str, Any]] = []
        self._replies: list[dict[str, Any]] = []
        self._listeners: dict[str, list[Callable[[Any], None]]] = {}
        self._lock = threading.Lock()
        self._started = False
        self._prepared = False
        self._plugins_started = False

    @property
    def events(self) -> list[dict[str, Any]]:
        """Outbound ``emit()`` messages received while the runtime is running."""
        with self._lock:
            return [dict(item) for item in self._events]

    @property
    def replies(self) -> list[dict[str, Any]]:
        """IPC reply envelopes recorded from :meth:`dispatch` / :meth:`invoke`."""
        with self._lock:
            return [dict(item) for item in self._replies]

    def clear_events(self) -> None:
        with self._lock:
            self._events.clear()

    def clear_replies(self) -> None:
        with self._lock:
            self._replies.clear()

    def take_events(self, event: str | None = None) -> list[dict[str, Any]]:
        """Return and clear recorded events (optionally filtered by name)."""
        with self._lock:
            if event is None:
                taken = list(self._events)
                self._events.clear()
                return taken
            kept: list[dict[str, Any]] = []
            taken: list[dict[str, Any]] = []
            for item in self._events:
                if item.get("event") == event:
                    taken.append(item)
                else:
                    kept.append(item)
            self._events[:] = kept
            return taken

    def listen(
        self, event: str, handler: Callable[[Any], None]
    ) -> Callable[[], None]:
        """Subscribe to ``emit(event, ...)`` payloads; returns an unlisten fn."""
        if not isinstance(event, str) or not event:
            raise ValueError("event name must be a non-empty string")
        with self._lock:
            self._listeners.setdefault(event, []).append(handler)

        def unlisten() -> None:
            with self._lock:
                handlers = self._listeners.get(event)
                if not handlers:
                    return
                try:
                    handlers.remove(handler)
                except ValueError:
                    return
                if not handlers:
                    self._listeners.pop(event, None)

        return unlisten

    def start(self) -> MockRuntime:
        if self._started:
            return self
        if self.app is not None and self._prepare_app and not self._prepared:
            self.app.prepare()
            self._prepared = True
        self._start_plugins_if_needed()
        self.runtime.start()
        EMITTER.set_transport(self._on_transport)
        self._started = True
        return self

    def stop(self) -> None:
        if not self._started:
            return
        EMITTER.set_transport(None)
        self.router.cancel_all()
        self.runtime.stop()
        if self.app is not None and self._plugins_started:
            self.app.plugins.shutdown()
            self._plugins_started = False
            from pywing.menu_api import reset_menu_controller
            from pywing.window_api import reset_window_controller

            reset_menu_controller()
            reset_window_controller()
        self._started = False

    def __enter__(self) -> MockRuntime:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def invoke(
        self,
        cmd: str,
        args: dict[str, Any] | None = None,
        *,
        timeout: float = 5.0,
    ) -> Any:
        """Invoke a command and return its result (raises :class:`InvokeError`)."""
        reply = self.invoke_reply(cmd, args, timeout=timeout)
        if not reply.get("ok"):
            raise InvokeError(reply)
        return reply.get("result")

    def invoke_reply(
        self,
        cmd: str,
        args: dict[str, Any] | None = None,
        *,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Invoke a command and return the full IPC reply envelope."""
        self._ensure_started()
        msg_id = str(next(self._id_counter))
        return self.dispatch(
            {"id": msg_id, "cmd": cmd, "args": args or {}},
            timeout=timeout,
        )

    def dispatch(
        self,
        message: str | dict[str, Any],
        *,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        """Send a frontend-shaped IPC message and wait for the reply."""
        self._ensure_started()
        done = threading.Event()
        box: list[dict[str, Any]] = []

        def on_done(payload: dict[str, Any]) -> None:
            self._record_reply(payload)
            box.append(payload)
            done.set()

        self.router.dispatch(
            message,
            runtime=self.runtime,
            on_done=on_done,
            window=self.window_id,
        )
        if not done.wait(timeout):
            raise TimeoutError(f"invoke timed out after {timeout}s")
        return box[0]

    def handle_message(self, message: str | dict[str, Any]) -> dict[str, Any]:
        """Synchronous IPC path (same as :meth:`IpcRouter.handle_message`)."""
        return self.router.handle_message(message)

    def host_factory(self) -> Callable[[App], Host]:
        """``(App) -> Host`` factory for :meth:`pywing.app.App.run`.

        Example::

            runtime = MockRuntime(prepare_app=False)
            app.run(host_factory=runtime.host_factory())
            assert runtime.invoke("greet", {"name": "Ada"}) == "..."
            runtime.stop()
        """
        mock = self

        class MockHost:
            def __init__(self, app: App) -> None:
                if mock.app is None:
                    mock.app = app
                    mock.registry = app.registry
                    mock.router = app.router
                elif mock.app is not app:
                    raise ValueError("MockRuntime is already bound to a different App")
                # App.run already called prepare().
                mock._prepared = True
                mock._prepare_app = False

            def run(self) -> None:
                mock.start()

        return MockHost

    def _start_plugins_if_needed(self) -> None:
        if self.app is None or self._plugins_started:
            return
        from pywing.platforms.capabilities import PlatformServices

        self.app.plugins.startup(
            app=self.app,
            registry=self.app.registry,
            base_dir=self.app.base_dir,
            services=PlatformServices(),
        )
        self._plugins_started = True

    def _ensure_started(self) -> None:
        if not self._started:
            raise RuntimeError("MockRuntime is not started; use as a context manager")

    def _on_transport(self, window: int | None, message: dict[str, Any]) -> None:
        del window  # mock host does not fan out by window
        if "event" in message:
            self._record_event(message)

    def _record_event(self, message: dict[str, Any]) -> None:
        handlers: list[Callable[[Any], None]] = []
        with self._lock:
            self._events.append(dict(message))
            event_name = message.get("event")
            if isinstance(event_name, str):
                handlers = list(self._listeners.get(event_name, ()))
        payload = message.get("payload")
        for handler in handlers:
            try:
                handler(payload)
            except Exception:  # noqa: BLE001 — listeners must not break emit
                pass

    def _record_reply(self, message: dict[str, Any]) -> None:
        with self._lock:
            self._replies.append(dict(message))


def mock_runtime(
    registry: CommandRegistry | None = None,
    *,
    app: App | None = None,
    **kwargs: Any,
) -> MockRuntime:
    """Convenience constructor matching Tauri's ``mockIPC`` naming style."""
    return MockRuntime(registry, app=app, **kwargs)


__all__ = [
    "E2ESession",
    "E2ETimeoutError",
    "InvokeError",
    "MockRuntime",
    "launch",
    "mock_runtime",
]
