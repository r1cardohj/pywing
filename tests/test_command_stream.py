from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

from pywing import (
    CancellationToken,
    CommandContext,
    current_command_ctx,
    schema,
)
from pywing.async_runtime import AsyncRuntime
from pywing.commands import CommandRegistry, run_command
from pywing.ipc import (
    IpcRouter,
    cancel_all_for_app,
    cancel_window_for_app,
    tag_caller_window,
)


@schema
class Chunk:
    index: int
    text: str


def wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    assert predicate()


def test_current_command_ctx_outside_command_raises() -> None:
    try:
        _ = current_command_ctx.window_id
    except RuntimeError as exc:
        assert "only available" in str(exc)
    else:
        raise AssertionError("current_command_ctx should require a command context")


def test_context_var_isolation_and_sync_thread_propagation() -> None:
    registry = CommandRegistry()

    async def slow(name: str, delay: float) -> tuple[str, int | None, bool]:
        await asyncio.sleep(delay)
        return (current_command_ctx.call_id or "", current_command_ctx.window_id, name == "a")

    def in_thread(value: str) -> str:
        assert current_command_ctx.cancellation_token is not None
        return f"{value}:{current_command_ctx.window_id}"

    registry.register("slow", slow)
    registry.register("in_thread", in_thread)
    runtime = AsyncRuntime()
    runtime.start()

    async def run_all():
        return await asyncio.gather(
            run_command(registry, "slow", {"name": "a", "delay": 0.03}, context=CommandContext(CancellationToken(), 11, "a")),
            run_command(registry, "slow", {"name": "b", "delay": 0.01}, context=CommandContext(CancellationToken(), 22, "b")),
            run_command(registry, "in_thread", {"value": "ok"}, context=CommandContext(CancellationToken(), 33, "c")),
        )

    try:
        future = asyncio.run_coroutine_threadsafe(run_all(), runtime.loop)
        results = future.result(timeout=2)
        assert results == [("a", 11, True), ("b", 22, False), "ok:33"]
    finally:
        runtime.stop()


def test_middleware_order_context_and_next_once_rule() -> None:
    registry = CommandRegistry()
    order: list[str] = []

    @registry.middleware
    async def outer(next_call):
        order.append(f"outer-before:{current_command_ctx.call_id}")
        result = await next_call()
        order.append("outer-after")
        return result

    @registry.middleware()
    def inner(next_call):
        order.append("inner-before")
        return next_call()

    async def work(value: str) -> str:
        order.append(f"handler:{value}")
        return value.upper()

    registry.register("work", work)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry)
    replies: list[dict[str, Any]] = []
    try:
        router.dispatch(
            {"id": "m1", "cmd": "work", "args": {"value": "hello"}},
            runtime=runtime,
            on_done=replies.append,
            window=7,
        )
        wait_until(lambda: len(replies) == 1)
        assert replies[0] == {"id": "m1", "ok": True, "result": "HELLO"}
        assert order == [
            "outer-before:m1",
            "inner-before",
            "handler:hello",
            "outer-after",
        ]
        assert current_command_ctx is not None
        try:
            _ = current_command_ctx.window_id
        except RuntimeError:
            pass
        else:
            raise AssertionError("context leaked after command")
    finally:
        runtime.stop()

    twice = CommandRegistry()

    async def bad_next(next_call):
        await next_call()
        await next_call()

    twice.middleware(bad_next)
    twice.register("noop", lambda: 1)

    async def direct():
        return await run_command(twice, "noop", {})

    try:
        asyncio.run(direct())
    except RuntimeError as exc:
        assert "only be called once" in str(exc)
    else:
        raise AssertionError("calling next twice should fail")


def test_stream_backpressure_item_validation_and_end() -> None:
    registry = CommandRegistry()
    pulled: list[int] = []

    async def numbers(count: int) -> AsyncIterator[Chunk]:
        for index in range(count):
            pulled.append(index)
            await asyncio.sleep(0.01)
            yield Chunk(index=index, text=f"n{index}")

    registry.register("numbers", numbers)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry)
    messages: list[dict[str, Any]] = []
    try:
        router.dispatch(
            {"id": "s1", "cmd": "numbers", "args": {"count": 4}, "stream": True, "stream_credits": 2},
            runtime=runtime,
            on_done=messages.append,
            window=3,
        )
        wait_until(lambda: len(messages) == 2)
        time.sleep(0.06)
        assert [m["value"]["index"] for m in messages] == [0, 1]
        assert pulled == [0, 1, 2], "at most one item may be prefetched for end detection"

        router.dispatch(
            {"type": "pywing.stream.credit", "id": "s1", "count": 2},
            runtime=runtime,
            on_done=messages.append,
        )
        wait_until(lambda: any(m.get("event") == "end" for m in messages))
        values = [m["value"] for m in messages if m.get("event") == "next"]
        assert values == [
            {"index": 0, "text": "n0"},
            {"index": 1, "text": "n1"},
            {"index": 2, "text": "n2"},
            {"index": 3, "text": "n3"},
        ]
        assert messages[-1] == {"type": "pywing.stream", "id": "s1", "event": "end"}
        wait_until(lambda: router.active_count() == 0)
    finally:
        router.cancel_all()
        runtime.stop()


def test_cancel_async_and_sync_commands_and_stream_cleanup() -> None:
    registry = CommandRegistry()
    started = threading.Event()
    closed = threading.Event()
    sync_started = threading.Event()
    sync_stopped = threading.Event()

    async def slow() -> str:
        started.set()
        try:
            await asyncio.sleep(30)
            return "unreachable"
        finally:
            closed.set()

    def blocking() -> str:
        sync_started.set()
        try:
            while True:
                current_command_ctx.cancellation_token.raise_if_cancelled()
                threading.Event().wait(0.01)
        except BaseException:
            sync_stopped.set()
            raise

    stream_closed = threading.Event()

    async def endless() -> AsyncIterator[str]:
        try:
            yield "first"
            await asyncio.sleep(30)
        finally:
            stream_closed.set()

    registry.register("slow", slow)
    registry.register("blocking", blocking)
    registry.register("endless", endless)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry)
    replies: list[dict[str, Any]] = []
    stream_messages: list[dict[str, Any]] = []
    try:
        router.dispatch({"id": "c1", "cmd": "slow", "args": {}}, runtime=runtime, on_done=replies.append)
        assert started.wait(1)
        assert router.cancel("c1") is True
        assert closed.wait(1)
        time.sleep(0.05)
        assert replies == []

        router.dispatch({"id": "c2", "cmd": "blocking", "args": {}}, runtime=runtime, on_done=replies.append)
        assert sync_started.wait(1)
        assert router.cancel("c2") is True
        assert sync_stopped.wait(1)

        router.dispatch(
            {"id": "st", "cmd": "endless", "args": {}, "stream": True},
            runtime=runtime,
            on_done=stream_messages.append,
        )
        wait_until(lambda: len(stream_messages) == 1)
        assert stream_messages[0]["value"] == "first"
        router.dispatch(
            {"type": "pywing.cancel", "id": "st"},
            runtime=runtime,
            on_done=stream_messages.append,
        )
        assert stream_closed.wait(1)
        time.sleep(0.05)
        assert len(stream_messages) == 1
        wait_until(lambda: router.active_count() == 0)
        assert router.cancel("missing") is False
    finally:
        router.cancel_all()
        runtime.stop()


def test_cancel_window_only_cancels_calls_from_that_window() -> None:
    registry = CommandRegistry()

    async def wait(value: str) -> str:
        await asyncio.sleep(0.05)
        return value

    registry.register("wait", wait)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry)
    replies: dict[str, dict[str, Any]] = {}

    def save(payload):
        replies[payload["id"]] = payload

    try:
        for msg_id, window in (("a", 1), ("b", 2), ("c", 1)):
            router.dispatch(
                {"id": msg_id, "cmd": "wait", "args": {"value": msg_id}},
                runtime=runtime,
                on_done=save,
                window=window,
            )
        assert router.cancel_window(1) == 2
        wait_until(lambda: "b" in replies)
        assert replies["b"] == {"id": "b", "ok": True, "result": "b"}
        assert "a" not in replies and "c" not in replies
    finally:
        router.cancel_all()
        runtime.stop()


def test_cross_window_control_messages_cannot_cancel_other_window() -> None:
    registry = CommandRegistry()
    started = threading.Event()

    async def slow() -> str:
        started.set()
        await asyncio.sleep(30)
        return "done"

    registry.register("slow", slow)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry)
    replies = []
    try:
        router.dispatch(
            {"id": "owner", "cmd": "slow", "args": {}},
            runtime=runtime,
            on_done=replies.append,
            window=10,
        )
        assert started.wait(1)
        router.dispatch(
            {"type": "pywing.cancel", "id": "owner"},
            runtime=runtime,
            on_done=replies.append,
            window=20,
        )
        assert router.active_count() == 1
        assert router.cancel_window(10) == 1
        assert router.active_count() == 0
    finally:
        router.cancel_all()
        runtime.stop()


def test_stream_items_serialize_without_schema_and_non_stream_errors() -> None:
    registry = CommandRegistry()

    async def raw_item() -> AsyncIterator[Chunk]:
        yield {"index": "raw", "extra": True}  # type: ignore[misc]

    async def failing_stream() -> AsyncIterator[str]:
        yield "before-error"
        raise RuntimeError("stream boom")

    async def non_stream() -> str:
        return "not a stream"

    registry.register("raw_item", raw_item)
    registry.register("failing_stream", failing_stream)
    registry.register("non_stream", non_stream)
    runtime = AsyncRuntime()
    runtime.start()
    router = IpcRouter(registry, debug=False)
    messages: list[dict[str, Any]] = []
    try:
        for msg_id, cmd in (
            ("raw", "raw_item"),
            ("failing", "failing_stream"),
            ("plain", "non_stream"),
        ):
            router.dispatch(
                {"id": msg_id, "cmd": cmd, "args": {}, "stream": True},
                runtime=runtime,
                on_done=messages.append,
            )
        wait_until(lambda: sum(m.get("event") in ("end", "error") for m in messages) == 3)
        by_id: dict[str, list[dict[str, Any]]] = {}
        for message in messages:
            by_id.setdefault(str(message.get("id")), []).append(message)
        assert [m["event"] for m in by_id["raw"]] == ["next", "end"]
        assert by_id["raw"][0]["value"] == {"index": "raw", "extra": True}
        assert [m["event"] for m in by_id["failing"]] == ["next", "error"]
        assert by_id["failing"][-1]["error"] == "stream boom"
        assert "code" not in by_id["failing"][-1]
        assert by_id["plain"][-1]["event"] == "error"
        assert "async iterator" in by_id["plain"][-1]["error"]
    finally:
        router.cancel_all()
        runtime.stop()


def test_host_tagged_window_context_and_stub_router_compatibility() -> None:
    registry = CommandRegistry()
    registry.register("win", lambda: current_command_ctx.window_id)
    runtime = AsyncRuntime()
    runtime.start()
    replies = []
    try:
        IpcRouter(registry).dispatch(
            tag_caller_window({"id": "tagged", "cmd": "win", "args": {}}, 42),
            runtime=runtime,
            on_done=replies.append,
        )
        wait_until(lambda: len(replies) == 1)
        assert replies[0]["result"] == 42
    finally:
        runtime.stop()

    cancel_window_for_app(SimpleNamespace(), 1)
    cancel_all_for_app(SimpleNamespace())
    calls = []
    router_stub = SimpleNamespace(
        cancel_window=lambda window: calls.append(("window", window)),
        cancel_all=lambda: calls.append(("all",)),
    )
    cancel_window_for_app(SimpleNamespace(router=router_stub), 3)
    cancel_all_for_app(SimpleNamespace(router=router_stub))
    assert calls == [("window", 3), ("all",)]


def test_handler_self_cancellation_returns_cancelled_error() -> None:
    registry = CommandRegistry()

    async def stop_self() -> str:
        current_command_ctx.cancel()
        current_command_ctx.raise_if_cancelled()
        return "unreachable"

    registry.register("stop_self", stop_self)
    runtime = AsyncRuntime()
    runtime.start()
    replies: list[dict[str, Any]] = []
    try:
        IpcRouter(registry).dispatch(
            {"id": "self", "cmd": "stop_self", "args": {}},
            runtime=runtime,
            on_done=replies.append,
        )
        wait_until(lambda: len(replies) == 1)
        assert replies[0]["ok"] is False
        assert replies[0]["code"] == "cancelled"
    finally:
        runtime.stop()


def test_handle_message_supports_current_context() -> None:
    registry = CommandRegistry()
    registry.register("ctx", lambda: current_command_ctx.call_id)
    reply = IpcRouter(registry).handle_message({"id": 9, "cmd": "ctx", "args": {}})
    assert reply == {"id": 9, "ok": True, "result": "9"}
