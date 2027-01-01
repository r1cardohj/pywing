from __future__ import annotations

import ctypes as c
import struct
import sys
from typing import Any

import pytest

import pywing
from pywing.host.context import HostUiContext
from pywing.ui import CodeEditor, TextArea
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.elements import TextInput
from pywing.ui.events import UiEvent
from pywing.ui.protocol import Transaction
from pywing.ui.signal import Signal
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []
        self.text_calls: list[tuple[int, int, int, int, str]] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)

    def text_command(
        self, node_id: int, command: int, a: int, b: int, text: str
    ) -> int:
        self.text_calls.append((node_id, command, a, b, text))
        return 1


def test_textarea_properties_and_signal_binding() -> None:
    area = TextArea(
        "hello\nworld",
        placeholder="body",
        word_wrap=False,
        tab_indent=True,
        tab_width=2,
        font_family="Menlo",
        line_height=20.0,
        on_submit=lambda: None,
        role="editor",
    )
    assert isinstance(area, TextInput)
    assert area.kind == p.NodeKind.TEXT_INPUT
    assert isinstance(area.value_signal, Signal)
    assert area.properties[p.PROP_MULTILINE] is True
    assert isinstance(area.properties[p.PROP_MULTILINE], bool)
    assert area.properties[p.PROP_TEXT_WRAP] is False
    assert area.properties[p.PROP_TAB_INDENT] is True
    assert area.properties[p.PROP_TAB_WIDTH] == 2
    assert isinstance(area.properties[p.PROP_TAB_WIDTH], int)
    assert area.properties[p.PROP_FONT_FAMILY] == "Menlo"
    assert area.properties[p.PROP_LINE_HEIGHT] == 20.0
    assert area.properties[p.PROP_ROLE] == "editor"
    assert area.properties[p.PROP_PLACEHOLDER] == "body"
    assert area.properties[p.PROP_READ_ONLY] is False
    assert area.event_mask & p.EVENT_CHANGE
    assert area.event_mask & p.EVENT_SUBMIT

    assert area.text == "hello\nworld"
    assert area.value == "hello\nworld"
    area.text = "changed"
    assert area.text == "changed"
    assert area.value_signal.value == "changed"
    area.value = "via-value"
    assert area.text == "via-value"
    area.set_text("via-set")
    assert area.text == "via-set"


def test_textarea_signal_value_and_defaults() -> None:
    sig = Signal("shared")
    area = TextArea(sig, word_wrap=True, tab_indent=False)
    assert area.value_signal is sig
    assert area.properties[p.PROP_TEXT_WRAP] is True
    assert area.properties[p.PROP_TAB_INDENT] is False
    assert area.properties[p.PROP_TAB_WIDTH] == 4
    assert p.PROP_FONT_FAMILY not in area.properties
    assert p.PROP_LINE_HEIGHT not in area.properties
    assert p.PROP_ROLE not in area.properties

    for bad in (0, 33, -1, 2.5, True, "4"):
        with pytest.raises(ValueError):
            TextArea(tab_width=bad)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        TextArea(object())  # type: ignore[arg-type]


def test_codeeditor_preset_defaults() -> None:
    editor = CodeEditor("x = 1\n", indent_width=2, placeholder="code")
    expected_family = "Menlo" if sys.platform == "darwin" else "Consolas"
    assert isinstance(editor, TextArea)
    assert editor.properties[p.PROP_FONT_FAMILY] == expected_family
    assert editor.properties[p.PROP_FONT_SIZE] == 13.0
    assert editor.properties[p.PROP_TEXT_WRAP] is False
    assert editor.properties[p.PROP_TAB_INDENT] is True
    assert editor.properties[p.PROP_TAB_WIDTH] == 2
    assert editor.properties[p.PROP_PLACEHOLDER] == "code"

    custom = CodeEditor(font_family="JetBrains Mono", word_wrap=True, tab_width=8)
    assert custom.properties[p.PROP_FONT_FAMILY] == "JetBrains Mono"
    assert custom.properties[p.PROP_TEXT_WRAP] is True
    assert custom.properties[p.PROP_TAB_WIDTH] == 8


def test_exports_only_from_pywing_ui_and_protocol_v2() -> None:
    assert p.PROTOCOL_VERSION == 2
    assert p.ABI_MAJOR == 1
    assert "TextArea" not in pywing.__all__
    assert "CodeEditor" not in pywing.__all__
    assert not hasattr(pywing, "TextArea")
    assert not hasattr(pywing, "CodeEditor")
    assert p.PROP_MULTILINE == 0x030C
    assert p.PROP_TAB_INDENT == 0x030D
    assert p.PROP_TAB_WIDTH == 0x030E


def test_transaction_encodes_textarea_props_with_expected_value_types() -> None:
    tx = Transaction()
    area = TextArea("a\nb", tab_width=4, word_wrap=True)
    tx.create_node(5, area.kind)
    for prop, value in area.properties.items():
        tx.set_property(5, prop, value)
    data = tx.finish()
    offset = 0
    found: dict[int, int] = {}
    while offset < len(data):
        size, opcode, _flags = struct.unpack_from("<IHH", data, offset)
        if opcode == int(p.OpCode.SET_PROPERTY):
            _node, prop, vtype = struct.unpack_from("<QII", data, offset + 8)
            found[prop] = vtype
        offset += size
    assert found[p.PROP_MULTILINE] == int(p.ValueType.BOOL)
    assert found[p.PROP_TEXT_WRAP] == int(p.ValueType.BOOL)
    assert found[p.PROP_TAB_INDENT] == int(p.ValueType.BOOL)
    assert found[p.PROP_TAB_WIDTH] == int(p.ValueType.INT32)
    assert found[p.PROP_TEXT] == int(p.ValueType.STRING)


def test_builder_wires_text_command_and_native_transaction() -> None:
    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    area = TextArea("alpha\nbeta")
    builder.attach(NativeView(lambda: area))

    assert area._node_id is not None
    assert area._text_command is not None
    area.undo()
    assert native.text_calls == [(area._node_id, 1, 0, 0, "")]

    replacement = TextArea("next")
    tx = Transaction()
    builder._reconcile(int(area._node_id), replacement, tx)
    assert replacement._text_command is not None
    replacement.select_all()
    assert native.text_calls[-1] == (replacement._node_id, 3, 0, 0, "")
    builder.close()


def test_builder_does_not_echo_engine_text_back_to_native() -> None:
    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    sig = Signal("start")
    area = TextArea(sig)
    builder.attach(NativeView(lambda: area))

    before = len(native.batches)
    builder.dispatch(UiEvent(p.EventType.CHANGE, int(area._node_id), 1, value="native\nedit"))
    assert sig.value == "native\nedit"
    assert area.properties[p.PROP_TEXT] == "native\nedit"
    assert len(native.batches) == before

    area.text = "external"
    assert len(native.batches) == before + 1
    assert native.batches[-1].endswith(b"external")
    builder.close()


def _attached_fake_area(
    text: str = "alpha\nbeta",
    *,
    results: dict[int, list[int]] | None = None,
    caret: int = 0,
    anchor: int = 0,
) -> tuple[TextArea, list[tuple[int, int, int, int, str]]]:
    area = TextArea(text)
    calls: list[tuple[int, int, int, int, str]] = []
    scripted = dict(results or {})

    def fake_cmd(node: int, cmd: int, a: int, b: int, t: str) -> int:
        calls.append((node, cmd, a, b, t))
        if cmd in scripted and scripted[cmd]:
            return scripted[cmd].pop(0)
        if cmd == 8:
            return caret
        if cmd == 9:
            return anchor
        return 1

    area._node_id = 42
    area._text_command = fake_cmd
    return area, calls


def test_textarea_command_methods_dispatch() -> None:
    area, calls = _attached_fake_area(results={1: [1, 0], 2: [1, 0], 5: [1, 0]})
    assert area.undo() is True
    assert area.undo() is False
    assert area.redo() is True
    assert area.redo() is False
    area.select_all()
    assert (42, 3, 0, 0, "") in calls

    area.set_selection(7)
    assert calls[-1] == (42, 4, 7, 7, "")
    area.set_selection(8, 3)
    assert calls[-1] == (42, 4, 8, 3, "")
    area.set_selection(-4, -2)
    assert calls[-1] == (42, 4, 0, 0, "")

    assert area.insert_text("hi") is True
    assert calls[-1] == (42, 5, 0, 0, "hi")
    assert area.replace_selection("bye") is False
    assert calls[-1] == (42, 5, 0, 0, "bye")

    assert area.replace_range(2, 5, "mid") is True
    assert calls[-2] == (42, 4, 2, 5, "")
    assert calls[-1] == (42, 5, 0, 0, "mid")


def test_textarea_selection_selected_text_and_caret_props() -> None:
    area, calls = _attached_fake_area("你好\n世界", caret=5, anchor=3)
    assert area.selection() == (3, 5)
    assert area.selected_text() == "世界"
    assert area.caret_position == 5
    assert area.anchor_position == 3
    assert (42, 8, 0, 0, "") in calls
    assert (42, 9, 0, 0, "") in calls


def test_textarea_replace_all_one_set_text_undo_step() -> None:
    area, calls = _attached_fake_area("Beta beta BETA")
    count = area.replace_all("beta", r"\1", case_sensitive=False)
    assert count == 3
    assert calls == [(42, 6, 0, 0, r"\1 \1 \1")]
    assert area.text == "Beta beta BETA"  # native change event updates the Signal

    calls.clear()
    area2, calls2 = _attached_fake_area("Beta beta BETA")
    assert area2.replace_all("beta", "x", case_sensitive=True) == 1
    assert calls2 == [(42, 6, 0, 0, "Beta x BETA")]

    calls2.clear()
    assert area2.replace_all("missing", "x") == 0
    assert calls2 == []
    assert area2.replace_all("", "x") == 0
    assert calls2 == []


def test_textarea_find_wrap_and_selection() -> None:
    area, calls = _attached_fake_area("one two beta three beta", caret=9)
    idx = area.find("beta")
    assert idx == 19  # second "beta" found forward from caret 9
    assert calls[-1] == (42, 4, 19, 23, "")

    calls.clear()
    # From caret 8 with query "one" wraps around to index 0 and selects it.
    area.value_signal.set("one two beta three beta")
    assert area.find("one") == 0
    assert calls[-1] == (42, 4, 0, 3, "")

    calls.clear()
    assert area.find("ONE", start=0, case_sensitive=True, wrap=False) is None
    assert all(c[1] != 4 for c in calls)

    assert area.find("BETA", start=0, case_sensitive=False) == 8
    assert area.find("", start=0) is None
    assert area.find("one", start=0, wrap=True) == 0


def test_textarea_commands_require_running_view() -> None:
    area = TextArea("abc")
    for call in (
        area.undo,
        area.redo,
        area.select_all,
        lambda: area.set_selection(0, 1),
        area.selection,
        lambda: area.insert_text("x"),
    ):
        with pytest.raises(RuntimeError, match="running native view"):
            call()

    area._node_id = 5
    area._text_command = None
    with pytest.raises(RuntimeError):
        area.undo()
    area._text_command = lambda *_args: 1
    area._node_id = None
    with pytest.raises(RuntimeError):
        area.undo()


def test_textarea_find_match_selection_requires_view() -> None:
    area = TextArea("foo bar foo")
    with pytest.raises(RuntimeError, match="running native view"):
        area.find("bar", start=0)
    assert area.find("missing", start=0) is None


class _FakeFn:
    def __init__(self, result: Any = 0) -> None:
        self.argtypes: Any = None
        self.restype: Any = None
        self.result = result
        self.calls: list[tuple[Any, ...]] = []

    def __call__(self, *args: Any) -> Any:
        self.calls.append(args)
        if self.restype is c.POINTER(c.c_void_p) or callable(self.result):
            return self.result(*args) if callable(self.result) else self.result
        return self.result


class _FakeHostDll:
    _name = "<fake-host>"

    def __init__(self) -> None:
        self.fns: dict[str, _FakeFn] = {}
        self.proto = _FakeFn(p.PROTOCOL_VERSION)
        self.abi = _FakeFn(p.ABI_MAJOR)
        self.build_stamp = _FakeFn(None)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if name == "pn_ui_get_protocol_version":
            return self.proto
        if name == "pn_ui_get_abi_major":
            return self.abi
        if name == "pn_ui_get_build_stamp":
            return None
        if name not in self.fns:
            self.fns[name] = _FakeFn(0)
        return self.fns[name]


def test_host_ui_context_text_command_binding_and_error(monkeypatch) -> None:
    monkeypatch.setattr("pywing.host.context.verify_host_protocol", lambda _dll: None)
    dll = _FakeHostDll()

    def on_text_command(_host, node, cmd, a, b, text_bytes, out_ptr):
        assert node == 12 and cmd == 4 and a == 1 and b == 3
        assert text_bytes == "你好".encode("utf-8")
        c.cast(out_ptr, c.POINTER(c.c_int32)).contents.value = 99
        return 0

    fn = _FakeFn(on_text_command)
    dll.fns["pn_host_text_command"] = fn

    ctx = HostUiContext(dll, 123)
    assert ctx.text_command(12, 4, 1, 3, "你好") == 99
    assert fn.argtypes[1] is c.c_uint32

    def failing(*_args):
        return -1

    fn.result = failing
    with pytest.raises(Exception, match="text_command"):
        ctx.text_command(12, 4, 1, 3, "你好")
