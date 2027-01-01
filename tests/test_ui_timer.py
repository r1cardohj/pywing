from __future__ import annotations

import asyncio
import queue
import threading
import time
from pathlib import Path

import pytest

from pywing import App
from pywing.ui import Timer
from pywing.ui.dispatch import clear_ui_dispatcher, set_ui_dispatcher


@pytest.fixture(autouse=True)
def _clean_dispatcher():
    clear_ui_dispatcher()
    yield
    clear_ui_dispatcher()


def test_timer_single_shot_fires_once_and_deactivates() -> None:
    fired = threading.Event()
    count: list[int] = []

    t = Timer(
        0.03,
        lambda: (count.append(1), fired.set()),
        repeat=False,
    )
    t.start()
    assert fired.wait(2.0)
    time.sleep(0.08)
    assert count == [1]
    assert t.is_active is False
    t.stop()


def test_timer_repeat_fires_multiple_times_and_stops_cleanly() -> None:
    count = 0
    lock = threading.Lock()

    def cb() -> None:
        nonlocal count
        with lock:
            count += 1

    t = Timer(0.03, cb, repeat=True)
    assert t.is_active is False
    t.start()
    assert t.is_active is True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        with lock:
            if count >= 3:
                break
        time.sleep(0.01)
    t.stop()
    assert t.is_active is False
    with lock:
        snapshot = count
    assert snapshot >= 3
    time.sleep(0.12)
    with lock:
        assert count == snapshot


def test_timer_restart_generation_prevents_stale_ticks() -> None:
    count = 0
    lock = threading.Lock()

    def cb() -> None:
        nonlocal count
        with lock:
            count += 1

    t = Timer(0.06, cb, repeat=True)
    for _ in range(5):
        t.start()
        time.sleep(0.01)
    time.sleep(0.1)
    with lock:
        mid = count
    time.sleep(0.1)
    with lock:
        delta = count - mid
    assert 1 <= delta <= 3
    t.stop()


def test_timer_context_manager_and_callback_alias_and_validation() -> None:
    fired = threading.Event()
    with Timer(10.0, repeat=False, on_timeout=lambda: None) as t:
        assert t.is_active is True
        t.stop()
        assert t.is_active is False
        t.callback = lambda: fired.set()
        t.on_timeout()
        assert fired.is_set()

    with pytest.raises(ValueError):
        Timer(0.1, lambda: None, on_timeout=lambda: None)
    with pytest.raises(ValueError):
        Timer(0, lambda: None, repeat=True)
    with pytest.raises(ValueError):
        Timer(float("nan"), lambda: None, repeat=False)
    with pytest.raises(ValueError):
        Timer(-1, lambda: None, repeat=False)


def test_timer_single_shot_classmethod() -> None:
    fired = threading.Event()
    t = Timer.single_shot(0.02, fired.set)
    assert fired.wait(2.0)
    assert t.is_active is False


def test_timer_post_scheduler_routes_callbacks() -> None:
    scheduled: queue.Queue = queue.Queue()
    calls: list[str] = []

    def post(fn) -> None:
        scheduled.put(fn)

    t = Timer(0.02, lambda: calls.append("ran"), repeat=False, post=post)
    t.start()
    deadline = time.monotonic() + 2.0
    while scheduled.empty() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not scheduled.empty()
    assert calls == []
    scheduled.get_nowait()()
    assert calls == ["ran"]
    assert t.is_active is False


def test_timer_uses_global_dispatcher_and_async_callback() -> None:
    dispatcher_queue: queue.Queue = queue.Queue()
    set_ui_dispatcher(dispatcher_queue.put, threading.get_ident() + 1)
    done = threading.Event()

    async def cb() -> None:
        await asyncio.sleep(0.01)
        done.set()

    t = Timer(0.02, cb, repeat=False)
    t.start()
    deadline = time.monotonic() + 2.0
    while dispatcher_queue.empty() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not dispatcher_queue.empty()
    assert not done.is_set()
    dispatcher_queue.get_nowait()()
    assert done.wait(2.0)


def test_app_call_later_routes_through_app_post() -> None:
    app = App(title="Timer app", splash=False, base_dir=Path.cwd())
    posted: list = []
    executed: list[str] = []

    class FakeSession:
        _stopping = threading.Event()

        def post_async(self, fn) -> None:
            posted.append(fn)

        def post(self, fn):
            return fn()

    app._attach_native_session(FakeSession())
    timer = app.call_later(0.02, lambda: executed.append("tick"))
    try:
        assert timer.is_active is True
        deadline = time.monotonic() + 2.0
        while not posted and time.monotonic() < deadline:
            time.sleep(0.01)
        assert posted
        assert executed == []
        for fn in list(posted):
            posted.clear()
            fn()
        assert executed == ["tick"]
    finally:
        timer.stop()
