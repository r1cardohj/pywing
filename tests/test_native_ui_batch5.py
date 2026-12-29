from __future__ import annotations

import sys
import time

import pytest
from native_ui_support import (
    NATIVE_UI_AVAILABLE,
    native_ui_library,
    native_window_context,
)

from pywing import (
    Button,
    Column,
    Icon,
    NativeView,
    PointerEvent,
    Signal,
    Text,
    TextInput,
)
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.native import (
    CURSOR_POINTER,
    CURSOR_TEXT,
    POINTER_DOWN,
    POINTER_MOVE,
    POINTER_UP,
    NativeUiError,
)

PN_FRAME_PRESENTED = 1 << 0


class FakeFocusNative:
    def __init__(self) -> None:
        self.focused: list[int] = []
        self.batches: list[bytes] = []

    def apply(self, data: bytes):
        self.batches.append(data)
        return None

    def focus_node(self, node: int) -> None:
        self.focused.append(node)


def _drain(context, builder: UiBuilder) -> None:
    skip_sequence: int | None = None
    while (event := context.next_event()) is not None:
        if skip_sequence is not None:
            if event.sequence == skip_sequence:
                continue
            skip_sequence = None
        if builder.dispatch(event):
            skip_sequence = event.sequence


def test_element_pointer_cursor_focus_props_and_event_mask() -> None:
    col = Column(
        Button("inner", on_pointer=lambda e: None, cursor="pointer"),
        on_key=lambda e: None,
        on_pointer=lambda e: None,
        focusable=True,
        focus_scope=True,
        cursor="resize-h",
    )
    assert col.event_mask & p.EVENT_POINTER
    assert col.event_mask & p.EVENT_KEY
    assert col.properties[p.PROP_FOCUSABLE] is True
    assert col.properties[p.PROP_FOCUS_SCOPE] is True
    assert col.properties[p.PROP_CURSOR] == 4
    assert Icon("check", on_pointer=lambda e: None).event_mask & p.EVENT_POINTER
    with pytest.raises(ValueError, match="cursor"):
        Column(cursor="not-a-cursor")


def test_builder_pointer_dispatch_bubble_stop_and_focus_helper() -> None:
    native = FakeFocusNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    received: list[PointerEvent] = []
    keys: list[object] = []
    child = Text("child")
    parent = Column(
        child,
        on_pointer=lambda e: received.append(e) or True,
        on_key=lambda e: keys.append(e) or True,
    )
    builder.attach(NativeView(lambda: parent))
    _ = child
    node = builder.node_id(child)

    detail = (2 << 16) | (1 << 8) | 2  # modifiers=CTRL, button=1, move
    parent_event = type("E", (), {
        "type": p.EventType.POINTER,
        "node": builder.node_id(parent),
        "sequence": 1,
        "detail": detail,
        "value": p.Point(12, 34),
    })()
    assert builder.dispatch(
        type("E", (), {
            "type": p.EventType.POINTER,
            "node": node,
            "sequence": 1,
            "detail": detail,
            "value": p.Point(12, 34),
        })()
    ) is False
    received.clear()
    consumed = builder.dispatch(parent_event)
    assert consumed is True
    assert received == [PointerEvent(12.0, 34.0, 1, 2, "move")]

    key_consumed = builder.dispatch(
        type("E", (), {
            "type": p.EventType.KEY,
            "node": builder.node_id(parent),
            "sequence": 2,
            "detail": 27,
            "value": 0,
        })()
    )
    assert key_consumed is True and len(keys) == 1 and keys[0].key == 27

    builder.focus(child)
    assert native.focused == [node]
    with pytest.raises(KeyError):
        builder.node_id(Text("detached"))


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_native_pointer_capture_click_fallback_and_bubble_stop() -> None:
    track_events: list[PointerEvent] = []
    parent_events: list[PointerEvent] = []
    child_events: list[PointerEvent] = []
    card_clicks: list[str] = []

    track = Column(
        Column(width=40, height=20),
        width=120,
        height=40,
        on_pointer=lambda e: track_events.append(e),
    )
    block_child = Column(
        width=60,
        height=30,
        on_pointer=lambda e: child_events.append(e) or True,
    )
    pass_child = Column(
        width=60,
        height=30,
        on_pointer=lambda e: child_events.append(e) or False,
    )
    parent = Column(block_child, pass_child, on_pointer=lambda e: parent_events.append(e))
    leaf = Column(width=50, height=20, on_pointer=lambda e: None)
    card_inner = Column(
        leaf,
        width=150,
        height=50,
        on_click=lambda: card_clicks.append("card-leaf"),
    )
    with native_window_context(600, 400) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(
            NativeView(
                lambda: Column(track, parent, card_inner, gap=10, padding=10)
            )
        )
        context.frame()

        # Pointer capture: down inside track, move/up outside its bounds.
        tx_bounds = context.node_bounds(builder.node_id(track))
        x0 = tx_bounds["x"] + 10
        y0 = tx_bounds["y"] + 10
        context.pointer(POINTER_DOWN, x0, y0, 1)
        context.pointer(POINTER_MOVE, 520, 350, 0)
        context.pointer(POINTER_UP, 520, 350, 1)
        _drain(context, builder)
        assert [e.phase for e in track_events] == ["down", "move", "up"]
        assert abs(track_events[1].x - 520) < 0.01

        # Bubble stop: block_child returns True -> parent not called for it.
        for child_el, expected_parent_events in ((block_child, 0), (pass_child, 1)):
            cb = context.node_bounds(builder.node_id(child_el))
            cx, cy = cb["x"] + 10, cb["y"] + 10
            child_events.clear()
            parent_events.clear()
            context.pointer(POINTER_DOWN, cx, cy, 1)
            context.pointer(POINTER_UP, cx, cy, 1)
            _drain(context, builder)
            assert len(child_events) == 2  # down + up both reach child
            down_count = sum(1 for e in parent_events if e.phase == "down")
            assert down_count == expected_parent_events

        # Click on a pointer-subscribed non-click leaf falls back to clickable parent.
        lb = context.node_bounds(builder.node_id(leaf))
        lx, ly = lb["x"] + 5, lb["y"] + 5
        context.pointer(POINTER_DOWN, lx, ly, 1)
        context.pointer(POINTER_UP, lx, ly, 1)
        _drain(context, builder)
        assert card_clicks == ["card-leaf"]


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_native_focus_scope_escape_bubble_and_restore() -> None:
    modal_open = Signal(False)
    esc_events: list[int] = []

    def on_input_key(e) -> bool:
        esc_events.append(e.key)
        return False  # let Escape bubble to modal root

    def on_modal_key(e) -> bool:
        if e.key == 27:
            modal_open.set(False)
            return True
        return False

    modal_input = TextInput("hello", width=200, height=36, on_key=on_input_key)
    modal_btn = Button("OK", width=80, height=32)
    modal = Column(
        modal_input,
        modal_btn,
        visible=modal_open,
        overlay=True,
        focus_scope=True,
        width=260,
        height=160,
        x=20,
        y=20,
        on_key=on_modal_key,
    )
    invoker = Button("Open modal", width=120, height=36, on_click=lambda: modal_open.set(True))
    outside_btn = Button("Outside", width=100, height=36)

    with native_window_context(500, 360) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(NativeView(lambda: Column(invoker, outside_btn, modal, gap=10)))
        context.frame()

        invoker_id = builder.node_id(invoker)
        input_id = builder.node_id(modal_input)
        modal_id = builder.node_id(modal)

        context.focus_node(invoker_id)
        assert context.focused_node() == invoker_id
        modal_open.set(True)
        context.frame()
        assert context.focused_node() == input_id

        # Tab is trapped within modal scope (never reaches outside buttons).
        for _ in range(8):
            context.key(9, down=True)
            context.key(9, down=False)
            context.frame()
            assert context.focused_node() in (input_id, builder.node_id(modal_btn))

        # Programmatic focus outside scope is pulled back into scope.
        context.focus_node(builder.node_id(outside_btn))
        assert context.focused_node() in (input_id, builder.node_id(modal_btn))

        # Escape bubbles from TextInput to modal Column handler -> closes & restores focus.
        context.key(27, down=True)
        context.key(27, down=False)
        _drain(context, builder)
        assert esc_events and esc_events[-1] == 27
        assert modal_open.value is False
        assert context.focused_node() == invoker_id
        with pytest.raises(NativeUiError):
            context.focus_node(999999)
        _ = modal_id


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_native_caret_blink_next_frame_ns_and_idle_stop() -> None:
    field = TextInput(Signal(""), width=200, height=36)
    button = Button("Other", width=100, height=36)
    with native_window_context(400, 200) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(NativeView(lambda: Column(field, button, gap=10)))
        context.frame()

        context.focus_node(builder.node_id(field))
        assert context.focused_node() == builder.node_id(field)
        first = context.frame()
        assert first.next_frame_ns > 0

        idle_early = context.frame()
        assert not (idle_early.flags & PN_FRAME_PRESENTED)
        assert idle_early.next_frame_ns > 0

        time.sleep(0.56)
        blink = context.frame()
        assert blink.flags & PN_FRAME_PRESENTED
        assert blink.next_frame_ns > 0

        context.focus_node(builder.node_id(button))
        context.frame()
        settled = context.frame()
        assert settled.next_frame_ns == 0
        assert not (settled.flags & PN_FRAME_PRESENTED)


@pytest.mark.skipif(
    sys.platform != "win32" or not NATIVE_UI_AVAILABLE,
    reason="Windows backend timer/cursor integration",
)
def test_win_backend_caret_timer_stops_on_blur_and_cursor_shapes() -> None:
    import win32con
    import win32gui

    from pywing.platforms.win.ui_backend import NativeUiBackend
    from pywing.platforms.win.win32_window import create_main_window, destroy_window
    from pywing.platforms.win.windows_host_common import NATIVE_FRAME_TIMER_ID

    holder: dict[str, NativeUiBackend] = {}

    def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        backend = holder.get("backend")
        if backend is not None:
            if msg == win32con.WM_TIMER and wparam == NATIVE_FRAME_TIMER_ID:
                backend.on_frame_timer()
                return 0
            if msg == win32con.WM_PAINT:
                _hdc, ps = win32gui.BeginPaint(hwnd)
                try:
                    backend.paint()
                finally:
                    win32gui.EndPaint(hwnd, ps)
                return 0
            if backend.handle_message(msg, wparam, lparam):
                return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    window = create_main_window(title="batch5 backend", width=400, height=200, wndproc=wndproc)
    field = TextInput(Signal(""), width=200, height=36)
    button = Button("B", width=100, height=36)
    backend = NativeUiBackend(
        window.hwnd,
        NativeView(lambda: Column(field, button, gap=8, padding=8)),
        dll=native_ui_library(),
        width=400,
        height=200,
        post=lambda fn: fn(),
    )
    holder["backend"] = backend
    presents: list[int] = []
    original_frame = backend.context.frame

    def counted_frame():
        result = original_frame()
        if result.flags & PN_FRAME_PRESENTED:
            presents.append(result.next_frame_ns)
        return result

    backend.context.frame = counted_frame  # type: ignore[method-assign]
    try:
        backend.paint()
        backend.context.focus_node(backend.builder.node_id(field))
        backend.paint()

        def pump_for(seconds: float) -> None:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                win32gui.PumpWaitingMessages()
                time.sleep(0.02)

        presents.clear()
        pump_for(1.35)
        assert 1 <= len(presents) <= 5  # caret blink ticks, not a busy loop

        # Blur window focus -> blink stops, timer killed, zero presents while idle.
        backend.context.focus(False)
        backend.paint()
        assert backend._frame_timer_active is False
        presents.clear()
        pump_for(1.0)
        assert presents == []

        # Cursor shapes follow hover target through WM_MOUSEMOVE and WM_SETCURSOR.
        input_bounds = backend.node_bounds(backend.builder.node_id(field))
        ix = int(input_bounds["x"] + 10)
        iy = int(input_bounds["y"] + 10)
        lparam = ix | (iy << 16)
        backend.handle_message(win32con.WM_MOUSEMOVE, 0, lparam)
        assert backend._cursor_kind == CURSOR_TEXT
        assert backend.handle_message(win32con.WM_SETCURSOR, 0, 0) is True

        btn_bounds = backend.node_bounds(backend.builder.node_id(button))
        bx, by = int(btn_bounds["x"] + 5), int(btn_bounds["y"] + 5)
        backend.handle_message(win32con.WM_MOUSEMOVE, 0, bx | (by << 16))
        assert backend._cursor_kind == CURSOR_POINTER
    finally:
        backend.destroy()
        destroy_window(window.hwnd)
