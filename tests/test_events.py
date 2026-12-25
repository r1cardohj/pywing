from __future__ import annotations

import threading

import pytest

from pywing.events import EMITTER, EventEmitter, emit


@pytest.fixture(autouse=True)
def _detach_global_emitter():
    EMITTER.set_transport(None)
    yield
    EMITTER.set_transport(None)


def test_emit_without_host_is_dropped() -> None:
    emitter = EventEmitter()
    assert emitter.is_bound is False
    # Background work may outlive its window; this must not raise.
    assert emitter.emit("tick", {"i": 1}) is False


def test_emit_message_shape_matches_bridge() -> None:
    sent: list[tuple[int | None, dict]] = []
    emitter = EventEmitter()
    emitter.set_transport(lambda hwnd, message: sent.append((hwnd, message)))

    assert emitter.emit("progress", {"step": 1}) is True
    assert sent == [(None, {"event": "progress", "payload": {"step": 1}})]
    # An "id" key would make the bridge treat this as an invoke() settlement.
    assert "id" not in sent[0][1]


def test_emit_defaults_to_null_payload() -> None:
    sent: list[tuple[int | None, dict]] = []
    emitter = EventEmitter()
    emitter.set_transport(lambda hwnd, message: sent.append((hwnd, message)))

    emitter.emit("ping")
    assert sent[0][1] == {"event": "ping", "payload": None}


def test_emit_targets_single_window() -> None:
    sent: list[tuple[int | None, dict]] = []
    emitter = EventEmitter()
    emitter.set_transport(lambda hwnd, message: sent.append((hwnd, message)))

    emitter.emit("tick", 1, hwnd=42)
    assert sent[0][0] == 42


@pytest.mark.parametrize("name", ["", None, 7])
def test_emit_rejects_bad_event_names(name) -> None:
    emitter = EventEmitter()
    emitter.set_transport(lambda hwnd, message: None)
    with pytest.raises(ValueError):
        emitter.emit(name)  # type: ignore[arg-type]


def test_transport_failure_does_not_raise() -> None:
    def broken(hwnd, message) -> None:
        raise RuntimeError("window is gone")

    emitter = EventEmitter()
    emitter.set_transport(broken)
    assert emitter.emit("tick") is False


def test_detach_stops_delivery() -> None:
    sent: list[tuple[int | None, dict]] = []
    emitter = EventEmitter()
    emitter.set_transport(lambda hwnd, message: sent.append((hwnd, message)))
    emitter.set_transport(None)

    assert emitter.is_bound is False
    assert emitter.emit("tick") is False
    assert sent == []


def test_module_level_emit_uses_global_emitter() -> None:
    sent: list[tuple[int | None, dict]] = []
    EMITTER.set_transport(lambda hwnd, message: sent.append((hwnd, message)))

    assert emit("tick", {"i": 1}) is True
    assert sent[0][1]["event"] == "tick"


def test_emit_is_thread_safe() -> None:
    sent: list[tuple[int | None, dict]] = []
    lock = threading.Lock()
    emitter = EventEmitter()

    def transport(hwnd, message) -> None:
        with lock:
            sent.append((hwnd, message))

    emitter.set_transport(transport)

    def worker(index: int) -> None:
        for i in range(25):
            assert emitter.emit("tick", {"worker": index, "i": i})

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(sent) == 8 * 25


def test_early_event_buffer_fifo_cap_and_discard() -> None:
    from pywing.events import EarlyEventBuffer, is_event_payload

    buf = EarlyEventBuffer(max_per_window=3)
    for i in range(5):
        buf.buffer(10, {"seq": i})
    buf.buffer(20, {"seq": 99})

    assert buf.drain(10) == [{"seq": 2}, {"seq": 3}, {"seq": 4}]
    assert buf.drain(10) == []
    buf.discard(20)
    assert buf.drain(20) == []

    assert is_event_payload({"event": "x", "payload": 1}) is True
    assert is_event_payload({"id": 3, "ok": True, "result": 1}) is False
    assert is_event_payload({"ok": True}) is False
