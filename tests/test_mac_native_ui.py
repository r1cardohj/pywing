from __future__ import annotations

import ctypes
import importlib.util
import sys

import pytest

from pywing.platforms.mac.native_ui import NativeUiBackend
from pywing.ui import Button, NativeView, Signal, TextInput
from pywing.ui.native import (
    FEEDBACK_NEEDS_FRAME,
    POINTER_DOWN,
    POINTER_UP,
    VIEW_COMPOSITION,
    VIEW_DRAW,
    VIEW_KEY_DOWN,
    VIEW_POINTER_DOWN,
    VIEW_POINTER_UP,
    VIEW_TEXT,
    VIEW_WHEEL,
)
from pywing.ui.protocol import EventType

HAS_APPKIT = sys.platform == "darwin" and importlib.util.find_spec("AppKit") is not None

pytestmark = pytest.mark.skipif(
    not HAS_APPKIT,
    reason="legacy AppKit native UI tests require the optional PyObjC test dependency",
)


def _make_backend(fake_context) -> NativeUiBackend:
    backend = object.__new__(NativeUiBackend)
    backend.context = fake_context
    backend.window_id = 1
    backend.scale = 2.0
    backend.builder = None
    return backend


def test_mac_view_callback_routes_input_events_and_invalidation() -> None:
    class FakeContext:
        def __init__(self) -> None:
            self.calls: list[tuple] = []
            self.queued = [
                type(
                    "Ev",
                    (),
                    {
                        "type": EventType.CLICK,
                        "node": 7,
                        "sequence": 1,
                        "detail": 0,
                        "value": None,
                    },
                )()
            ]
            self.frame_calls = 0
            self.redraws = 0

        def pointer(self, kind, x, y, button):
            self.calls.append(("pointer", kind, x, y, button))
            return type("Fb", (), {"flags": FEEDBACK_NEEDS_FRAME})()

        def key(self, key, modifiers, *, down):
            self.calls.append(("key", key, modifiers, down))
            return type("Fb", (), {"flags": FEEDBACK_NEEDS_FRAME})()

        def text(self, text):
            self.calls.append(("text", text))
            return type("Fb", (), {"flags": FEEDBACK_NEEDS_FRAME})()

        def composition(self, text, cursor):
            self.calls.append(("composition", text, cursor))
            return type("Fb", (), {"flags": FEEDBACK_NEEDS_FRAME})()

        def next_event(self):
            return self.queued.pop(0) if self.queued else None

        def frame(self):
            self.frame_calls += 1

        def request_redraw(self):
            self.redraws += 1

    fake = FakeContext()
    backend = _make_backend(fake)
    dispatched: list = []
    backend.builder = type("B", (), {"dispatch": staticmethod(dispatched.append)})()

    backend._on_view_event(None, VIEW_POINTER_DOWN, 10, 20, 0, 0, 1, 0, None, 0)
    assert fake.calls[-1] == ("pointer", POINTER_DOWN, 10, 20, 1)
    assert len(dispatched) == 1

    backend._on_view_event(None, VIEW_POINTER_UP, 10, 20, 0, 0, 1, 0, None, 0)
    assert fake.calls[-1] == ("pointer", POINTER_UP, 10, 20, 1)
    backend._on_view_event(None, VIEW_KEY_DOWN, 0, 0, 0, 0, 13, 2, None, 0)
    assert fake.calls[-1] == ("key", 13, 2, True)

    cbuf = ctypes.create_string_buffer("中".encode("utf-8"))
    backend._on_view_event(
        None, VIEW_TEXT, 0, 0, 0, 0, 0, 0, ctypes.addressof(cbuf), len(cbuf.value)
    )
    assert fake.calls[-1] == ("text", "中")
    backend._on_view_event(
        None, VIEW_COMPOSITION, 0, 0, 0, 0, 1, 0, ctypes.addressof(cbuf), len(cbuf.value)
    )
    assert fake.calls[-1] == ("composition", "中", 1)

    backend._on_view_event(None, VIEW_DRAW, 0, 0, 0, 0, 0, 0, None, 0)
    assert fake.frame_calls == 1
    assert fake.redraws >= 1


@pytest.mark.skipif(
    sys.platform != "darwin", reason="requires AppKit and pywing_native.dylib"
)
def test_mac_native_view_ime_text_input_client_round_trip(tmp_path) -> None:
    from AppKit import NSApplication, NSBackingStoreBuffered, NSWindow
    from Foundation import NSMakeRange, NSMakeRect

    from pywing.platforms.mac.native_ui import DYLIB_PATH

    if not DYLIB_PATH.is_file():
        pytest.skip("pywing_native.dylib not built")

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(100, 100, 420, 200), 15, NSBackingStoreBuffered, False
    )
    window.setReleasedWhenClosed_(False)

    value = Signal("")
    clicked = []
    view_spec = NativeView(
        lambda: [
            TextInput(value, placeholder="输入"),
            Button("OK", on_click=lambda: clicked.append(True)),
        ][0]
    )
    scale = float(window.backingScaleFactor() or 1.0)
    backend = NativeUiBackend(
        4242,
        window,
        view_spec,
        width=int(round(420 * scale)),
        height=int(round(200 * scale)),
        scale=scale,
        post=lambda fn: fn(),
    )
    try:
        editor_node = next(
            node
            for node, element in backend.builder._elements.items()
            if isinstance(element, TextInput)
        )
        box = backend.context.node_bounds(editor_node)
        backend.context.pointer(POINTER_DOWN, box["x"] + 10, box["y"] + 10, 1)
        backend.context.pointer(POINTER_UP, box["x"] + 10, box["y"] + 10, 1)
        backend.drain_events()
        assert backend.context.focused_node() == editor_node

        content_view = window.contentView()
        content_view.setMarkedText_selectedRange_replacementRange_(
            "ni", NSMakeRange(1, 1), NSMakeRange(0, 0)
        )
        textbox = next(n for n in backend.context.snapshot() if n["role"] == "textbox")
        assert textbox["composing"] is True
        assert value.value == ""
        assert content_view.hasMarkedText() is True
        assert len(content_view.validAttributesForMarkedText()) > 0
        assert content_view.selectedRange().length == 1
        assert content_view.markedRange().length == 2

        caret_during_ime = backend.context.caret_rect(editor_node)
        assert caret_during_ime["x"] > box["x"]
        content_view.insertText_replacementRange_("你", NSMakeRange(0, 0))
        assert value.value == "你"
        textbox = next(n for n in backend.context.snapshot() if n["role"] == "textbox")
        assert textbox["composing"] is False
        assert content_view.hasMarkedText() is False

        shot = tmp_path / "ime-input.png"
        backend.context.capture_png(str(shot))
        assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    finally:
        try:
            backend.destroy()
        finally:
            window.close()


def test_mac_host_window_accepts_native_view(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from pywing import App
    from pywing.platforms import create_host

    monkeypatch.setenv("PYWING_DEV_URL", "")
    monkeypatch.setattr("sys.platform", "darwin")
    app = App(
        content=NativeView(lambda: TextInput(Signal(""))),
        base_dir=tmp_path,
        splash=False,
    )
    host = create_host(app)
    assert host.__class__.__name__ == "MacHost"


def test_mac_native_view_real_key_events_and_run_loop_repaint(tmp_path) -> None:
    from AppKit import (
        NSApplication,
        NSBackingStoreBuffered,
        NSDefaultRunLoopMode,
        NSEvent,
        NSWindow,
    )
    from Foundation import NSDate, NSMakeRect, NSRunLoop

    from pywing.platforms.mac.native_ui import DYLIB_PATH

    if not DYLIB_PATH.is_file():
        pytest.skip("pywing_native.dylib not built")

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(120, 120, 520, 300), 15, NSBackingStoreBuffered, False
    )
    window.setReleasedWhenClosed_(False)
    window.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)

    name = Signal("")
    submitted: list[str] = []
    spec = NativeView(
        lambda: TextInput(
            name,
            placeholder="Enter your name",
            on_submit=lambda: submitted.append(name.value),
            height=42,
        )
    )
    scale = float(window.backingScaleFactor() or 1.0)
    backend = NativeUiBackend(
        4243,
        window,
        spec,
        width=int(round(520 * scale)),
        height=int(round(300 * scale)),
        scale=scale,
        post=lambda fn: fn(),
    )
    paint_calls: list[int] = []
    original_paint = backend.paint

    def counted_paint() -> None:
        paint_calls.append(1)
        original_paint()

    backend.paint = counted_paint
    try:
        editor_node = next(
            node
            for node, element in backend.builder._elements.items()
            if isinstance(element, TextInput)
        )
        box = backend.context.node_bounds(editor_node)
        view_height = float(window.contentView().bounds().size.height)
        loc = (box["x"] + 12, view_height - (box["y"] + box["height"] / 2))
        down_event = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            1, loc, 0, 0, window.windowNumber(), None, 1, 1, 1.0
        )
        up_event = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            2, loc, 0, 0, window.windowNumber(), None, 1, 1, 1.0
        )
        window.sendEvent_(down_event)
        window.sendEvent_(up_event)
        assert backend.context.focused_node() == editor_node
        assert window.firstResponder() == window.contentView()

        def key_down(chars: str, key_code: int):
            return NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                10, loc, 0, 0, window.windowNumber(), None, chars, chars, False, key_code
            )

        content_view = window.contentView()
        for ch, code in [("A", 0), ("d", 2), ("a", 0)]:
            content_view.keyDown_(key_down(ch, code))
        assert name.value == "Ada"

        content_view.keyDown_(key_down("d", 2))
        content_view.keyDown_(key_down("\x7f", 0x33))
        assert name.value == "Ada"

        paint_calls.clear()
        content_view.keyDown_(key_down("\uF702", 0x7B))
        content_view.keyDown_(key_down("x", 7))
        assert name.value == "Adxa"
        NSRunLoop.mainRunLoop().runMode_beforeDate_(
            NSDefaultRunLoopMode, NSDate.dateWithTimeIntervalSinceNow_(0.15)
        )
        assert len(paint_calls) >= 1

        content_view.keyDown_(key_down("\r", 0x24))
        assert submitted == ["Adxa"]

        shot = tmp_path / "typed-greeting.png"
        backend.context.capture_png(str(shot))
        assert shot.stat().st_size > 1000
    finally:
        try:
            backend.destroy()
        finally:
            window.close()


def test_mac_select_all_via_menu_responder_chain() -> None:
    from AppKit import NSApplication, NSBackingStoreBuffered, NSEvent, NSWindow
    from Foundation import NSMakeRect

    from pywing.platforms.mac.native_ui import DYLIB_PATH

    if not DYLIB_PATH.is_file():
        pytest.skip("pywing_native.dylib not built")

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(150, 150, 320, 120), 15, NSBackingStoreBuffered, False
    )
    window.setReleasedWhenClosed_(False)

    value = Signal("hello world")
    spec = NativeView(lambda: TextInput(value, height=40))
    scale = float(window.backingScaleFactor() or 1.0)
    backend = NativeUiBackend(
        4244,
        window,
        spec,
        width=int(round(320 * scale)),
        height=int(round(120 * scale)),
        scale=scale,
        post=lambda fn: fn(),
    )
    try:
        editor_node = next(iter(backend.builder._elements))
        box = backend.context.node_bounds(editor_node)
        backend.context.pointer(POINTER_DOWN, box["x"] + 10, box["y"] + 10, 1)
        backend.context.pointer(POINTER_UP, box["x"] + 10, box["y"] + 10, 1)
        backend.drain_events()
        window.makeKeyAndOrderFront_(None)
        window.makeFirstResponder_(window.contentView())
        content_view = window.contentView()
        assert content_view.respondsToSelector_("selectAll:") is True

        content_view.selectAll_(None)
        z_event = NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
            10, (10, 10), 0, 0, window.windowNumber(), None, "Z", "Z", False, 6
        )
        content_view.keyDown_(z_event)
        assert value.value == "Z"

        content_view.keyDown_(
            NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                10, (10, 10), int(1 << 20), 0, window.windowNumber(), None, "a", "a", False, 0
            )
        )
        content_view.keyDown_(
            NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                10, (10, 10), 0, 0, window.windowNumber(), None, "Q", "Q", False, 12
            )
        )
        assert value.value == "Q"
    finally:
        try:
            backend.destroy()
        finally:
            window.close()


def test_mac_menu_clipboard_and_undo_selectors() -> None:
    from AppKit import NSApplication, NSBackingStoreBuffered, NSWindow
    from Foundation import NSMakeRect

    from pywing.platforms.mac.native_ui import DYLIB_PATH
    from pywing.ui.native import FEATURE_CLIPBOARD

    if not DYLIB_PATH.is_file():
        pytest.skip("pywing_native.dylib not built")

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(1)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(150, 150, 320, 120), 15, NSBackingStoreBuffered, False
    )
    window.setReleasedWhenClosed_(False)

    value = Signal("hello")
    backend = NativeUiBackend(
        4245,
        window,
        NativeView(lambda: TextInput(value, height=40)),
        width=int(round(320 * window.backingScaleFactor())),
        height=int(round(120 * window.backingScaleFactor())),
        scale=float(window.backingScaleFactor()),
        post=lambda fn: fn(),
    )
    try:
        if not (backend.context.features() & FEATURE_CLIPBOARD):
            pytest.skip("native UI library not rebuilt with clipboard support")
        editor_node = next(iter(backend.builder._elements))
        box = backend.context.node_bounds(editor_node)
        backend.context.pointer(POINTER_DOWN, box["x"] + 10, box["y"] + 10, 1)
        backend.context.pointer(POINTER_UP, box["x"] + 10, box["y"] + 10, 1)
        backend.drain_events()

        view = window.contentView()
        view.selectAll_(None)
        view.copy_(None)
        backend.context.key(35, 0, down=True)  # End, collapse selection
        view.paste_(None)
        assert value.value == "hellohello"
        view.undo_(None)
        assert value.value == "hello"
        view.redo_(None)
        assert value.value == "hellohello"
        view.selectAll_(None)
        view.cut_(None)
        assert value.value == ""
        view.paste_(None)
        assert value.value == "hellohello"
    finally:
        try:
            backend.destroy()
        finally:
            window.close()


def test_mac_view_wheel_event_forwarded_to_engine_wheel() -> None:
    calls = []
    feedback = type("Fb", (), {"flags": 0})()

    class FakeContext:
        def wheel(self, x, y, dx, dy, modifiers):
            calls.append((x, y, dx, dy, modifiers))
            return feedback

        def next_event(self):
            return None

    backend = _make_backend(FakeContext())
    backend._on_view_event(None, VIEW_WHEEL, 15.0, 25.0, 4.5, -32.0, 0, 1, None, 0)
    assert calls == [(15.0, 25.0, 4.5, -32.0, 1)]
