from __future__ import annotations

import threading

import pytest

import pywing.events as events_module
from pywing import emit as top_level_emit
from pywing import on as top_level_on
from pywing.events import EventBus, emit, off, on


@pytest.fixture(autouse=True)
def _clean_default_bus():
    events_module._BUS.clear()
    yield
    events_module._BUS.clear()


def test_subscribe_and_emit_delivers_payload_and_counts() -> None:
    bus = EventBus()
    received: list[object] = []
    bus.on("tick", received.append)

    assert bus.emit("tick", {"i": 1}) == 1
    assert bus.emit("tick") == 1
    assert bus.emit("other", 99) == 0
    assert received == [{"i": 1}, None]


def test_multiple_listeners_called_in_registration_order() -> None:
    bus = EventBus()
    order: list[str] = []
    bus.on("evt", lambda p: order.append(f"a:{p}"))
    bus.on("evt", lambda p: order.append(f"b:{p}"))

    assert bus.emit("evt", 7) == 2
    assert order == ["a:7", "b:7"]


def test_returned_unsubscribe_callable_removes_only_that_listener() -> None:
    bus = EventBus()
    a_calls: list[object] = []
    b_calls: list[object] = []
    unsub_a = bus.on("evt", a_calls.append)
    bus.on("evt", b_calls.append)

    assert callable(unsub_a)
    unsub_a()
    unsub_a()  # idempotent

    assert bus.emit("evt", "x") == 1
    assert a_calls == []
    assert b_calls == ["x"]


def test_off_removes_matching_callback_and_unknown_is_noop() -> None:
    bus = EventBus()
    calls: list[object] = []

    def handler(payload: object) -> None:
        calls.append(payload)

    bus.on("evt", handler)
    bus.off("other", handler)
    bus.off("evt", lambda p: None)
    assert bus.emit("evt", 1) == 1

    bus.off("evt", handler)
    assert bus.emit("evt", 2) == 0
    assert calls == [1]


def test_handler_exception_is_logged_and_isolated(caplog) -> None:
    bus = EventBus()
    seen: list[object] = []

    def bad(_payload: object) -> None:
        raise RuntimeError("boom")

    bus.on("evt", bad)
    bus.on("evt", seen.append)

    with caplog.at_level("ERROR", logger="pywing.events"):
        delivered = bus.emit("evt", 42)

    assert delivered == 1
    assert seen == [42]
    assert "event handler for 'evt' failed" in caplog.text


def test_clear_removes_all_listeners() -> None:
    bus = EventBus()
    bus.on("a", lambda p: None)
    bus.on("b", lambda p: None)
    bus.clear()
    assert bus.emit("a") == 0
    assert bus.emit("b") == 0


def test_listener_registered_during_emit_runs_next_time_only() -> None:
    bus = EventBus()
    late_calls: list[object] = []

    def first(payload: object) -> None:
        bus.on("evt", late_calls.append)

    bus.on("evt", first)
    assert bus.emit("evt", 1) == 1
    assert late_calls == []
    assert bus.emit("evt", 2) == 2
    assert late_calls == [2]


@pytest.mark.parametrize("name", ["", "   ", None, 123])
def test_on_rejects_invalid_event_names(name) -> None:
    bus = EventBus()
    with pytest.raises(ValueError):
        bus.on(name, lambda p: None)


@pytest.mark.parametrize("callback", [None, 123, "not callable"])
def test_on_rejects_non_callable_callback(callback) -> None:
    bus = EventBus()
    with pytest.raises(TypeError):
        bus.on("evt", callback)


def test_module_level_on_off_emit_and_top_level_exports() -> None:
    calls: list[object] = []
    unsub = on("app-event", calls.append)
    assert top_level_on is on
    assert top_level_emit is emit

    assert emit("app-event", "hello") == 1
    off("app-event", calls.append)
    assert emit("app-event", "ignored") == 0

    calls.clear()
    on("app-event", calls.append)
    unsub_other = off
    assert callable(unsub_other)
    unsub()
    assert emit("app-event") == 0
    assert calls == []


def test_module_level_off_unsubscribes() -> None:
    calls: list[object] = []

    def cb(p: object) -> None:
        calls.append(p)

    on("evt", cb)
    off("evt", cb)
    assert emit("evt", 1) == 0
    assert calls == []


def test_event_bus_is_thread_safe() -> None:
    bus = EventBus()
    lock = threading.Lock()
    received: list[int] = []
    bus.on("tick", lambda n: (lock.acquire(), received.append(n), lock.release()))

    def worker(start: int) -> None:
        for i in range(50):
            bus.emit("tick", start + i)

    threads = [threading.Thread(target=worker, args=(n * 100,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(received) == 300
