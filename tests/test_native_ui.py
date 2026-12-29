from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest

from pywing import App, Button, Column, NativeView, Signal, Text, WebView
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import UiEvent


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)


def counter_view(count: Signal[int]) -> NativeView:
    return NativeView(
        lambda: Column(
            Text(count.map(str), font_size=40),
            Button("Increment", on_click=lambda: count.update(lambda value: value + 1)),
            gap=12,
            padding=24,
            width="fill",
            height="fill",
            align="center",
            justify="center",
        )
    )


def test_app_accepts_native_content_without_frontend_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    view = counter_view(Signal(0))
    app = App(content=view, base_dir=tmp_path)
    assert app.content is view
    assert app.options.content is view
    assert app.options.url == "about:blank"


def test_app_wraps_url_in_web_content(tmp_path: Path) -> None:
    app = App(url="about:blank", base_dir=tmp_path)
    assert app.content == WebView("about:blank")
    with pytest.raises(ValueError, match="either content"):
        App(url="about:blank", content=counter_view(Signal(0)), base_dir=tmp_path)


def test_builder_click_updates_signal_and_emits_single_property_transaction() -> None:
    count = Signal(0)
    native = FakeNative()
    invalidated: list[bool] = []
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: invalidated.append(True))
    builder.attach(counter_view(count))
    button_node = next(
        node for node, element in builder._elements.items() if isinstance(element, Button)
    )

    builder.dispatch(UiEvent(p.EventType.CLICK, button_node, 1))

    assert count.value == 1
    assert len(native.batches) == 2
    assert invalidated == [True, True]
    update = native.batches[1]
    size, opcode, flags = struct.unpack_from("<IHH", update)
    assert size == len(update)
    assert opcode == p.OpCode.SET_PROPERTY
    assert flags == 0
    node, prop = struct.unpack_from("<QI", update, 8)
    value_type, text_size = struct.unpack_from("<II", update, 20)
    text_node = next(
        node_id for node_id, element in builder._elements.items() if isinstance(element, Text)
    )
    assert node == text_node
    assert prop == p.PROP_TEXT
    assert value_type == p.ValueType.STRING
    assert update[28:] == b"1"
    assert text_size == 1

    builder.close()
    count.set(2)
    assert len(native.batches) == 2


def test_signal_binding_is_marshalled_through_post() -> None:
    count = Signal(0)
    native = FakeNative()
    posted: list[object] = []
    builder = UiBuilder(native, post=posted.append, changed=lambda: None)
    builder.attach(counter_view(count))

    count.set(3)
    assert len(native.batches) == 1
    assert len(posted) == 1
    posted.pop()()
    assert len(native.batches) == 2
    assert native.batches[1].endswith(b"3")
    builder.close()


def test_transaction_encodes_layout_and_colors() -> None:
    transaction = p.Transaction()
    transaction.create_node(2, p.NodeKind.COLUMN)
    transaction.set_property(2, p.PROP_WIDTH, p.length("fill"))
    transaction.set_property(2, p.PROP_PADDING, p.insets((8, 12)))
    transaction.set_property(2, p.PROP_BACKGROUND, p.color("#10203040"))
    data = transaction.finish()
    assert struct.unpack_from("<IHH", data) == (20, p.OpCode.CREATE_NODE, 0)
    assert p.ValueType.LENGTH in data
    assert p.ValueType.INSETS in data
    assert p.ValueType.COLOR in data


def test_native_ui_bindings_tolerate_older_dll_exports() -> None:
    from pywing.ui.native import NativeUi

    class FakeFn:
        argtypes = None
        restype = None

        def __init__(self, result: int = 0) -> None:
            self.result = result

        def __call__(self, *args, **kwargs):
            return self.result

    class OldDll:
        def __init__(self) -> None:
            self._calls: list[str] = []

        pn_ui_get_abi_major = FakeFn(1)

        def __getattr__(self, name: str):
            if name in {
                "pn_ui_capture_png_utf8",
                "pn_ui_set_view_callback",
                "pn_ui_request_redraw",
                "pn_ui_get_features",
            }:
                raise AttributeError(name)
            return FakeFn()

    from pywing.ui.native import NativeUiContext

    native = NativeUi(OldDll())
    wrapper = NativeUiContext(native.dll, 1)
    wrapper.set_view_callback(None)
    wrapper.request_redraw()


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 host wheel routing")
def test_native_host_handles_vertical_and_horizontal_wheel() -> None:
    from native_ui_support import (
        native_host_runtime,
        send_host_message,
    )

    from pywing.host.backend import HostNativeBackend
    from pywing.ui import Row, Scroll

    v_offset = Signal(0.0)
    h_offset = Signal(0.0)
    vertical = Scroll(
        Column(*(Text(f"Row {i}", height=30) for i in range(30))),
        width=200,
        height=120,
        scroll_y=v_offset,
    )
    horizontal = Scroll(
        Row(*(Text(f"H{i}", width=60, height=40) for i in range(12))),
        orientation="horizontal",
        width=200,
        height=60,
        scroll_x=h_offset,
    )
    view = NativeView(lambda: Column(vertical, horizontal, gap=16, padding=12))

    with native_host_runtime(360, 320) as (context, _dll, host_ptr, hwnd):
        backend = HostNativeBackend(
            hwnd,
            view,
            host_ptr=host_ptr,
            context=context,
            post=lambda fn: fn(),
        )
        try:
            scrolls = [n for n in context.snapshot() if n["role"] == "scroll"]
            assert len(scrolls) == 2
            vb, hb = scrolls[0]["bounds"], scrolls[1]["bounds"]

            context.wheel(vb["x"] + 20, vb["y"] + 20, 0, 60)
            context.frame()
            backend.drain_events()
            assert v_offset.value == pytest.approx(60.0, abs=1.0)

            context.wheel(hb["x"] + 20, hb["y"] + 20, 50, 0)
            context.frame()
            backend.drain_events()
            assert h_offset.value == pytest.approx(50.0, abs=1.0)

            import ctypes as c

            user32 = c.WinDLL("user32", use_last_error=True)
            user32.ClientToScreen.argtypes = [
                c.c_void_p,
                c.POINTER(c.c_long * 2),
            ]

            def wheel_lparam(client_x: float, client_y: float) -> int:
                pt = (c.c_long * 2)(int(client_x), int(client_y))
                user32.ClientToScreen(hwnd, pt)
                return (pt[0] & 0xFFFF) | ((pt[1] & 0xFFFF) << 16)

            # Real WM_MOUSEWHEEL (120 = wheel up) reduces vertical scroll offset.
            before_v = v_offset.value
            send_host_message(
                hwnd,
                0x020A,
                120 << 16,
                wheel_lparam(vb["x"] + 20, vb["y"] + 20),
            )
            context.frame()
            backend.drain_events()
            assert v_offset.value < before_v

            before_h = h_offset.value
            # Real WM_MOUSEHWHEEL positive delta scrolls horizontally via C++ WndProc.
            send_host_message(
                hwnd,
                0x020E,
                120 << 16,
                wheel_lparam(hb["x"] + 20, hb["y"] + 20),
            )
            context.frame()
            backend.drain_events()
            assert h_offset.value > before_h
        finally:
            backend.destroy()
