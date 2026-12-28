from __future__ import annotations

import struct
import sys
from pathlib import Path
from types import SimpleNamespace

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


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 wheel message constants")
def test_win32_backend_handles_vertical_and_horizontal_wheel(monkeypatch: pytest.MonkeyPatch) -> None:
    import win32con

    from pywing.platforms.win import ui_backend
    from pywing.platforms.win.ui_backend import NativeUiBackend

    calls: list[tuple[float, float]] = []

    class FakeContext:
        def wheel(self, x, y, dx, dy, modifiers):
            calls.append((dx, dy))
            return type("Feedback", (), {"flags": 1})()

    backend = SimpleNamespace(
        context=FakeContext(),
        hwnd=1,
        scale=1.0,
        _high_surrogate=None,
        _modifiers=NativeUiBackend._modifiers,
        drain_events=lambda: None,
        ime=SimpleNamespace(position=lambda: None),
        invalidate=lambda: None,
    )
    monkeypatch.setattr(ui_backend.win32gui, "ScreenToClient", lambda hwnd, pt: pt)

    assert NativeUiBackend.handle_message(backend, win32con.WM_MOUSEWHEEL, 120 << 16, (10 << 16) | 20)
    assert NativeUiBackend.handle_message(backend, ui_backend.WM_MOUSEHWHEEL, 120 << 16, (10 << 16) | 20)
    assert calls == [(0.0, -48.0), (48.0, 0.0)]
