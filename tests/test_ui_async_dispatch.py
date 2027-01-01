from __future__ import annotations

import asyncio
import concurrent.futures
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pywing import App, Button, Column, NativeView, Signal, TextInput
from pywing.events import EventBus
from pywing.host.app_runner import _WorkerSession
from pywing.menu import MenuItem
from pywing.ui import protocol as p
from pywing.ui.action import Action, Shortcut
from pywing.ui.async_bridge import run_coroutine
from pywing.ui.builder import UiBuilder
from pywing.ui.dispatch import (
    clear_ui_dispatcher,
    get_ui_dispatcher,
    get_ui_thread_id,
    run_on_ui,
    set_ui_dispatcher,
)
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.shortcuts import ShortcutRouter


@pytest.fixture(autouse=True)
def _clean_dispatcher():
    clear_ui_dispatcher()
    yield
    clear_ui_dispatcher()


class FakeDispatcher:
    def __init__(self, thread_id: int | None = None) -> None:
        self.thread_id = threading.get_ident() if thread_id is None else thread_id
        self.queue: queue.Queue = queue.Queue()
        self.scheduled = 0

    def __call__(self, fn) -> None:
        self.scheduled += 1
        self.queue.put(fn)

    def flush_all(self) -> int:
        count = 0
        while True:
            try:
                fn = self.queue.get_nowait()
            except queue.Empty:
                return count
            fn()
            count += 1


class FakeNative:
    def apply(self, operations: bytes) -> None:
        pass


def _node_id(builder: UiBuilder, element) -> int:
    for node, item in builder._elements.items():
        if item is element:
            return node
    raise AssertionError("element not found")


def test_signal_background_set_marshals_and_coalesces_on_ui() -> None:
    dispatcher = FakeDispatcher(thread_id=threading.get_ident() + 999999)
    set_ui_dispatcher(dispatcher, dispatcher.thread_id)
    sig = Signal(0)
    values: list[int] = []
    unsub = sig._subscribe(values.append)

    def worker() -> None:
        for i in range(1, 51):
            sig.set(i)

    t = threading.Thread(target=worker)
    t.start()
    t.join(2.0)
    assert t.is_alive() is False

    assert sig.value == 50
    assert values == []
    assert dispatcher.scheduled == 1
    assert dispatcher.flush_all() == 1
    assert values == [50]

    sig.set(51)
    unsub()
    sig.set(52)
    dispatcher.flush_all()
    assert values == [50]

    sig._subscribe(values.append)
    set_ui_dispatcher(None)
    sig.set(99)
    assert values == [50, 99]
    assert get_ui_dispatcher() is None


def test_signal_inline_on_ui_thread_and_update_from_background() -> None:
    dispatcher = FakeDispatcher()
    set_ui_dispatcher(dispatcher, threading.get_ident())
    sig = Signal(1)
    seen: list[int] = []
    sig._subscribe(seen.append)

    sig.set(2)
    assert seen == [2]
    assert dispatcher.scheduled == 0

    result_box: list[int] = []

    def worker() -> None:
        result_box.append(sig.update(lambda n: n + 5))

    t = threading.Thread(target=worker)
    t.start()
    t.join(2.0)
    assert result_box == [7]
    assert seen == [2]
    dispatcher.flush_all()
    assert seen == [2, 7]
    assert get_ui_thread_id() == threading.get_ident()


def test_signal_deferred_flush_isolates_listener_exceptions() -> None:
    dispatcher = FakeDispatcher()
    set_ui_dispatcher(dispatcher, threading.get_ident() + 1)
    sig = Signal("a")
    seen: list[str] = []

    def bad(_value: str) -> None:
        raise ValueError("boom")

    sig._subscribe(bad)
    sig._subscribe(seen.append)
    t = threading.Thread(target=lambda: sig.set("b"))
    t.start()
    t.join(2.0)
    dispatcher.flush_all()
    assert seen == ["b"]


def test_run_on_ui_runs_inline_when_no_dispatcher_or_on_ui_thread() -> None:
    out: list[str] = []
    run_on_ui(lambda: out.append("inline"))
    assert out == ["inline"]

    dispatcher = FakeDispatcher()
    set_ui_dispatcher(dispatcher, threading.get_ident())
    run_on_ui(lambda: out.append("ui"))
    assert out == ["inline", "ui"]
    assert dispatcher.scheduled == 0


def test_builder_async_click_and_sync_semantics_no_unawaited_warnings() -> None:
    import warnings

    done = threading.Event()
    seen: list[str] = []

    async def on_click() -> None:
        await asyncio.sleep(0.02)
        seen.append("click-ran")
        done.set()

    async def on_key(_event) -> bool:
        await asyncio.sleep(0.01)
        seen.append("key-ran")
        return True

    async def on_pointer(_event) -> bool:
        await asyncio.sleep(0.01)
        seen.append("pointer-ran")
        return True

    async def on_change(value: str) -> None:
        await asyncio.sleep(0.01)
        seen.append(f"change:{value}")

    async def on_submit() -> None:
        await asyncio.sleep(0.01)
        seen.append("submit-ran")

    async def on_focus() -> None:
        await asyncio.sleep(0.01)
        seen.append("focus-ran")

    async def on_blur() -> None:
        await asyncio.sleep(0.01)
        seen.append("blur-ran")

    button = Button(
        "Go",
        on_click=on_click,
        on_key=on_key,
        on_pointer=on_pointer,
    )
    text_input = TextInput(
        "x",
        on_change=on_change,
        on_submit=on_submit,
        on_focus=on_focus,
        on_blur=on_blur,
    )
    builder = UiBuilder(FakeNative(), post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: Column(button, text_input)))
    btn_node = _node_id(builder, button)
    input_node = _node_id(builder, text_input)

    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            assert builder.dispatch(UiEvent(p.EventType.CLICK, btn_node, 1)) is True
            assert (
                builder.dispatch(
                    UiEvent(p.EventType.KEY, btn_node, 2, detail=65, value=0)
                )
                is False
            )
            assert (
                builder.dispatch(
                    UiEvent(p.EventType.POINTER, btn_node, 3, detail=1, value=None)
                )
                is False
            )
            assert (
                builder.dispatch(
                    UiEvent(p.EventType.CHANGE, input_node, 4, value="hello")
                )
                is False
            )
            assert (
                builder.dispatch(UiEvent(p.EventType.SUBMIT, input_node, 5)) is False
            )
            assert (
                builder.dispatch(
                    UiEvent(p.EventType.FOCUS_CHANGED, input_node, 6, detail=1)
                )
                is False
            )
            assert (
                builder.dispatch(
                    UiEvent(p.EventType.FOCUS_CHANGED, input_node, 7, detail=0)
                )
                is False
            )
            assert done.wait(2.0)
            deadline = time.monotonic() + 2.0
            expected = {
                "click-ran",
                "key-ran",
                "pointer-ran",
                "change:hello",
                "submit-ran",
                "focus-ran",
                "blur-ran",
            }
            while set(seen) != expected and time.monotonic() < deadline:
                time.sleep(0.01)
            assert set(seen) == expected
            time.sleep(0.05)
            runtime_warnings = [
                w for w in caught if issubclass(w.category, RuntimeWarning)
            ]
            assert runtime_warnings == []
    finally:
        builder.close()


def test_action_and_shortcut_async_trigger_and_disabled() -> None:
    ran: list[str] = []
    future: concurrent.futures.Future = concurrent.futures.Future()

    async def cb() -> None:
        await asyncio.sleep(0.01)
        ran.append("action")
        future.set_result(True)

    action = Action("Async Action", on_trigger=cb)
    assert action.trigger() is True
    assert future.result(timeout=2.0) is True
    assert ran == ["action"]

    disabled = Action("Disabled", on_trigger=cb, enabled=False)
    assert disabled.trigger() is False

    sc_future: concurrent.futures.Future = concurrent.futures.Future()

    async def sc_cb() -> None:
        sc_future.set_result("shortcut")

    sc = Shortcut("Ctrl+Shift+Y", sc_cb)
    router = ShortcutRouter()
    router.bind(sc)
    assert router.handle_key(KeyEvent(key=ord("Y"), modifiers=p.MOD_CTRL | p.MOD_SHIFT)) is True
    assert sc_future.result(timeout=2.0) == "shortcut"


def test_menu_item_async_callable_and_event_bus_async_handler() -> None:
    from pywing.host.native_events import HostEventBridge

    menu_done = threading.Event()

    async def menu_cb() -> None:
        await asyncio.sleep(0.01)
        menu_done.set()

    bridge = object.__new__(HostEventBridge)
    bridge._closed = False
    item = MenuItem("async-menu", "Async Menu", action=menu_cb)
    bridge._run_action(item)
    assert menu_done.wait(2.0)

    bus = EventBus()
    bus_done = threading.Event()

    async def handler(_payload) -> None:
        await asyncio.sleep(0.01)
        bus_done.set()

    bus.on("evt", handler)
    assert bus.emit("evt", 1) == 1
    assert bus_done.wait(2.0)


def test_app_post_invoke_headless_and_fake_session() -> None:
    app = App(title="Headless", splash=False, base_dir=Path.cwd())
    out: list[int] = []
    app.post(out.append, 3)
    assert out == [3]
    assert app.invoke(lambda x, y=0: x + y, 4, y=5) == 9

    calls: list[str] = []

    class FakeSession:
        _stopping = threading.Event()

        def post_async(self, fn) -> None:
            calls.append("post_async")
            fn()

        def post(self, fn):
            calls.append("post")
            return fn()

    session = FakeSession()
    app._attach_native_session(session)
    app.post(out.append, 10)
    assert out == [3, 10]
    assert app.invoke(lambda: 42) == 42
    assert calls == ["post_async", "post"]

    session._stopping.set()
    calls.clear()
    app.post(out.append, 20)
    assert out[-1] == 20
    assert calls == []
    app._detach_native_session(session)


def test_app_run_async_accepts_coroutine_and_factory_and_logs_errors() -> None:
    app = App(title="Async", splash=False, base_dir=Path.cwd())

    async def compute(x: int) -> int:
        await asyncio.sleep(0.01)
        return x * 2

    assert app.run_async(compute(21)).result(timeout=2.0) == 42
    assert app.run_async(lambda: compute(5)).result(timeout=2.0) == 10

    errors: list[BaseException] = []

    async def failing() -> None:
        raise RuntimeError("expected failure")

    fut = run_coroutine(failing, on_error=errors.append)
    with pytest.raises(RuntimeError, match="expected failure"):
        fut.result(timeout=2.0)
    deadline = time.monotonic() + 2.0
    while not errors and time.monotonic() < deadline:
        time.sleep(0.01)
    assert isinstance(errors[0], RuntimeError)


def test_worker_session_post_async_and_execute_posted() -> None:
    session = object.__new__(_WorkerSession)
    session.thread_id = threading.get_ident() + 1
    session._stopping = threading.Event()
    session._call_queue = queue.Queue()

    ran: list[str] = []
    session.post_async(lambda: ran.append("queued"))
    assert ran == []
    item = session._call_queue.get_nowait()
    assert item[2] is None

    def boom() -> None:
        raise ValueError("fire-and-forget failure")

    session._execute_posted((boom, None, None))
    session._execute_posted(item)
    assert ran == ["queued"]

    session.thread_id = threading.get_ident()
    assert session.post(lambda: "inline-result") == "inline-result"

    done = threading.Event()
    box: list[tuple[bool, object]] = []
    session._execute_posted((lambda: 7, box, done))
    assert done.is_set()
    assert box == [(True, 7)]


def test_worker_session_cleanup_clears_only_own_dispatcher() -> None:
    clear_ui_dispatcher()
    app = App(title="Cleanup", splash=False, base_dir=Path.cwd())

    def make_session(dll_quit: bool = True) -> _WorkerSession:
        session = object.__new__(_WorkerSession)
        session.app = app
        session.hwnd = 0
        session.host_ptr = 1
        session._cleaned = False
        session._stopping = threading.Event()
        session._plugins_started = False
        session.backend = None
        session._native_children = None
        session._event_bridge = None
        session.context = None
        session.dll = SimpleNamespace(
            pn_host_should_quit=lambda _h: dll_quit,
            pn_host_post_quit=lambda _h: None,
        )
        return session

    s1 = make_session()
    s2 = make_session()
    s1.thread_id = 111
    set_ui_dispatcher(s1.post_async, s1.thread_id, owner=s1)
    app._attach_native_session(s1)

    s2._cleanup()
    assert get_ui_dispatcher() == s1.post_async
    assert app._native_session is s1

    s1._cleanup()
    assert get_ui_dispatcher() is None
    assert app._native_session is None
