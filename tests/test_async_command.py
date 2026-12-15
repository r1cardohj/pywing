from __future__ import annotations

import asyncio
import time

from pywing.async_runtime import AsyncRuntime
from pywing.commands import CommandRegistry, call_command, run_command
from pywing.ipc import IpcRouter


def test_async_command_via_handle_message() -> None:
    registry = CommandRegistry()

    async def slow_add(a: int, b: int) -> int:
        await asyncio.sleep(0.01)
        return int(a) + int(b)

    registry.register("slow_add", slow_add)
    router = IpcRouter(registry)
    response = router.handle_message(
        {"id": "1", "cmd": "slow_add", "args": {"a": 2, "b": 3}}
    )
    assert response == {"id": "1", "ok": True, "result": 5}


def test_run_command_async() -> None:
    registry = CommandRegistry()

    async def ping() -> str:
        await asyncio.sleep(0)
        return "pong"

    registry.register("ping", ping)
    assert asyncio.run(run_command(registry, "ping", {})) == "pong"


def test_dispatch_does_not_block_and_replies() -> None:
    registry = CommandRegistry()

    async def slow() -> str:
        await asyncio.sleep(0.05)
        return "done"

    registry.register("slow", slow)
    router = IpcRouter(registry)
    runtime = AsyncRuntime()
    runtime.start()
    try:
        replies: list[dict] = []
        started = time.perf_counter()
        router.dispatch(
            {"id": "9", "cmd": "slow", "args": {}},
            runtime=runtime,
            on_done=replies.append,
        )
        # dispatch returns immediately
        assert time.perf_counter() - started < 0.05
        deadline = time.time() + 2.0
        while not replies and time.time() < deadline:
            time.sleep(0.01)
        assert replies == [{"id": "9", "ok": True, "result": "done"}]
    finally:
        runtime.stop()


def test_sync_command_still_works() -> None:
    registry = CommandRegistry()
    registry.register("echo", lambda value="": f"echo:{value}")
    assert call_command(registry, "echo", {"value": "x"}) == "echo:x"
