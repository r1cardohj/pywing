"""Headless MockRuntime: greet/invoke and streamed emit without a webview."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pywing.app import App
from pywing.commands import CommandRegistry
from pywing.events import EMITTER, emit
from pywing.testing import InvokeError, MockRuntime, mock_runtime


@pytest.fixture(autouse=True)
def _detach_global_emitter():
    EMITTER.set_transport(None)
    yield
    EMITTER.set_transport(None)


def _register_hello_commands(registry: CommandRegistry) -> None:
    def greet(name: str = "world") -> str:
        return f"Hello, {name}! (from Python)"

    async def slow_greet(name: str = "world", delay_ms: int = 10) -> str:
        await asyncio.sleep(max(0, int(delay_ms)) / 1000.0)
        return f"Hello, {name}! (async, {delay_ms}ms)"

    async def stream_greet(name: str = "world", steps: int = 5) -> str:
        steps = max(1, int(steps))
        for i in range(1, steps + 1):
            await asyncio.sleep(0)
            emit("greet-progress", {"step": i, "total": steps, "name": name})
        return f"Hello, {name}! (streamed {steps} events)"

    registry.register("greet", greet)
    registry.register("slow_greet", slow_greet)
    registry.register("stream_greet", stream_greet)


def test_invoke_greet_returns_result() -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)

    with MockRuntime(registry) as runtime:
        assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada! (from Python)"
        reply = runtime.invoke_reply("greet", {"name": "Bob"})
        assert reply == {
            "id": "2",
            "ok": True,
            "result": "Hello, Bob! (from Python)",
        }
        assert runtime.replies[-1] == reply


def test_invoke_async_command() -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)

    with MockRuntime(registry) as runtime:
        assert (
            runtime.invoke("slow_greet", {"name": "Ada", "delay_ms": 5})
            == "Hello, Ada! (async, 5ms)"
        )


def test_stream_greet_emits_progress_events() -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)
    seen: list[dict] = []

    with MockRuntime(registry) as runtime:
        unlisten = runtime.listen("greet-progress", seen.append)
        result = runtime.invoke("stream_greet", {"name": "Ada", "steps": 3})
        unlisten()

        assert result == "Hello, Ada! (streamed 3 events)"
        assert [payload["step"] for payload in seen] == [1, 2, 3]
        events = runtime.take_events("greet-progress")
        assert [event["payload"]["step"] for event in events] == [1, 2, 3]
        assert events[0] == {
            "event": "greet-progress",
            "payload": {"step": 1, "total": 3, "name": "Ada"},
        }
        assert runtime.events == []


def test_invoke_unknown_command_raises() -> None:
    with MockRuntime(CommandRegistry()) as runtime:
        with pytest.raises(InvokeError, match="unknown command"):
            runtime.invoke("nope", {})
        reply = runtime.invoke_reply("nope", {})
        assert reply["ok"] is False
        assert reply["id"] == "2"


def test_handle_message_sync_path() -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)
    runtime = mock_runtime(registry)
    # Sync path does not require start(); matches IpcRouter.handle_message.
    assert runtime.handle_message(
        {"id": "1", "cmd": "greet", "args": {"name": "Ada"}}
    ) == {"id": "1", "ok": True, "result": "Hello, Ada! (from Python)"}


def test_invoke_requires_started_runtime() -> None:
    runtime = MockRuntime(CommandRegistry())
    with pytest.raises(RuntimeError, match="not started"):
        runtime.invoke("greet")


def test_mock_runtime_with_app_prepare(tmp_path: Path) -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)
    app = App(base_dir=tmp_path, registry=registry, splash=False, tray=False)

    with MockRuntime(app=app) as runtime:
        assert "greet" in runtime.registry.names()
        assert "window_get_info" in runtime.registry.names()
        assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada! (from Python)"


def test_app_run_host_factory(tmp_path: Path) -> None:
    registry = CommandRegistry()
    _register_hello_commands(registry)
    app = App(base_dir=tmp_path, registry=registry, splash=False, tray=False)
    runtime = MockRuntime(prepare_app=False)

    app.run(host_factory=runtime.host_factory())
    try:
        assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada! (from Python)"
        assert (
            runtime.invoke("stream_greet", {"name": "Ada", "steps": 2})
            == "Hello, Ada! (streamed 2 events)"
        )
        assert len(runtime.take_events("greet-progress")) == 2
    finally:
        runtime.stop()
