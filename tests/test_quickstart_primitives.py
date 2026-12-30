from __future__ import annotations

import struct
from pathlib import Path

import pytest

from pywing import Button, Column, Text
from pywing.paths import user_data_dir
from pywing.plugins.config import (
    BUILTIN_PLUGINS,
    load_configured_plugins,
    plugin_import_targets,
)
from pywing.plugins.sqlite import SqlitePlugin
from pywing.ui import RadioGroup, Router, TextField
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes):
        self.batches.append(operations)
        return None


def opcodes(data: bytes) -> list[int]:
    result: list[int] = []
    offset = 0
    while offset < len(data):
        size, opcode, _flags = struct.unpack_from("<IHH", data, offset)
        result.append(opcode)
        offset += size
    return result


def make_builder() -> tuple[UiBuilder, FakeNative]:
    native = FakeNative()
    return UiBuilder(native, post=lambda fn: fn(), changed=lambda: None), native


def node_for(builder: UiBuilder, element) -> int:
    return next(nid for nid, el in builder._elements.items() if el is element)


# ---------------------------------------------------------------- RadioGroup


def test_radio_group_roles_and_click_selection() -> None:
    from pywing.ui import Signal

    value = Signal(1)
    calls: list = []
    group = RadioGroup(
        value,
        [(1, "选项一"), (2, "选项二"), {"value": 3, "label": "禁用项", "enabled": False}],
        on_change=lambda v: calls.append(v),
        transition=100,
    )
    assert value is group.value_signal
    items_box = group.children[0]
    assert items_box.properties[p.PROP_ROLE] == "radiogroup"
    assert len(group.item_rows) == 3
    for row in group.item_rows:
        assert row.properties[p.PROP_ROLE] == "radio"
        assert p.PROP_CHECKED in row.bindings
    assert group.item_rows[0].bindings[p.PROP_CHECKED].value is True
    assert group.item_rows[1].bindings[p.PROP_CHECKED].value is False

    assert group.item_rows[1].handlers["click"]() is True
    assert value.value == 2
    assert calls == [2]
    assert group.item_rows[0].bindings[p.PROP_CHECKED].value is False
    assert group.item_rows[1].bindings[p.PROP_CHECKED].value is True

    # Re-selecting same option does not fire on_change again.
    group.item_rows[1].handlers["click"]()
    assert calls == [2]

    # Disabled option click is a no-op.
    group.item_rows[2].handlers["click"]()
    assert value.value == 2

    builder, _ = make_builder()
    builder.attach(NativeView(lambda: group))
    r0_node = node_for(builder, group.item_rows[0])
    builder.dispatch(UiEvent(type=p.EventType.CLICK, node=r0_node, sequence=2))
    assert value.value == 1
    assert group.item_rows[0].bindings[p.PROP_CHECKED].value is True
    builder.close()


def test_radio_group_keyboard_navigation_and_disabled_group() -> None:
    from pywing.ui import Signal

    value = Signal(1)
    group = RadioGroup(
        value,
        [(1, "A"), (2, "B"), (3, "C", False), (4, "D")],
    )
    # Arrow down skips disabled option 3 -> moves 1 -> 2, then 2 -> 4 (wrap).
    assert group.item_rows[0].handlers["key"](KeyEvent(key=40, modifiers=0)) is True
    assert value.value == 2
    assert group.item_rows[1].handlers["key"](KeyEvent(key=40, modifiers=0)) is True
    assert value.value == 4
    # Wrap around forward -> 1.
    group.item_rows[3].handlers["key"](KeyEvent(key=40, modifiers=0))
    assert value.value == 1
    # Arrow up wraps backwards skipping disabled -> 4.
    group.item_rows[0].handlers["key"](KeyEvent(key=38, modifiers=0))
    assert value.value == 4
    # Space on unfocused handler selects its own option.
    group.item_rows[0].handlers["key"](KeyEvent(key=32, modifiers=0))
    assert value.value == 1

    disabled_signal = Signal(False)
    off_group = RadioGroup(False, [True, False], enabled=disabled_signal)
    assert off_group.item_rows[0].handlers["click"]() is False
    assert off_group.item_rows[1].handlers["key"](KeyEvent(key=40, modifiers=0)) is False
    assert off_group.value_signal.value is False


def test_radio_group_error_and_transition_props() -> None:
    from pywing.ui import Signal

    err = Signal("")
    group = RadioGroup(1, [(1, "A")], error=err, transition=120)
    err_text = group.children[1]
    assert err_text.properties[p.PROP_VISIBLE] is False
    err.set("请选择一个选项")
    assert err_text.bindings[p.PROP_VISIBLE].value is True
    ring = group.item_rows[0].children[0]
    assert ring.properties[p.PROP_TRANSITION] == 120.0

    err.set("请先选择")
    group.item_rows[0].handlers["click"]()
    assert group.value_signal.value == 1
    assert err.value == ""
    assert group.item_rows[0].properties[p.PROP_TEXT] == "A"


# -------------------------------------------------------------------- Router


def test_router_stack_and_keyed_for_lifecycle() -> None:
    changes: list[tuple[str, dict]] = []
    page_a_signal = __import__("pywing.ui.signal", fromlist=["Signal"]).Signal(0)
    holders: dict[str, object] = {}

    def home(params: dict):
        holders["home_signal_ref"] = page_a_signal
        holders["home_text"] = Text("首页")
        return Column(holders["home_text"], Button("去详情", on_click=lambda: router.push("detail", question_id=7)))

    def detail(params: dict):
        holders["detail_label"] = f"问题 {params.get('question_id')}"
        return Column(Text(holders["detail_label"]))

    router = Router(
        {"home": home, "detail": detail},
        initial="home",
        on_route_change=lambda name, params: changes.append((name, params)),
        on_root_back=lambda: holders.__setitem__("root_back", holders.get("root_back", 0) + 1),
    )
    assert router.current.value["name"] == "home"
    assert router.can_back is False

    builder, _native = make_builder()
    builder.attach(NativeView(lambda: router))
    old_text_node = node_for(builder, holders["home_text"])

    router.push("detail", question_id=3)
    assert router.depth == 2 and router.can_back is True
    assert old_text_node not in builder._elements
    assert holders["detail_label"] == "问题 3"
    detail_text_node = next(
        nid for nid, el in builder._elements.items()
        if isinstance(el, Text) and el.properties.get(p.PROP_TEXT) == "问题 3"
    )
    assert detail_text_node in builder._elements

    # Backspace in a TextInput context is untouched; Alt+Left triggers back.
    handled = router.handlers["key"](KeyEvent(key=37, modifiers=p.MOD_ALT))
    assert handled is True
    assert router.current.value["name"] == "home"
    assert router.depth == 1
    assert detail_text_node not in builder._elements

    # At root back returns False and invokes on_root_back without crashing.
    root_handler = router.handlers["key"](KeyEvent(key=37, modifiers=p.MOD_ALT))
    assert root_handler is False
    assert holders.get("root_back") == 1

    router.replace("detail", {"question_id": 99})
    assert router.depth == 1 and router.current.value["params"] == {"question_id": 99}
    with pytest.raises(ValueError, match="unknown route"):
        router.push("missing")
    builder.close()


def test_router_disposes_removed_page_signal_subscriptions() -> None:
    from pywing.ui import Signal

    counter = Signal(0)
    router = Router(
        {
            "a": lambda _p: Text(counter.map(lambda v: f"count {v}")),
            "b": lambda _p: Text("page b"),
        },
        initial="a",
    )
    builder, native = make_builder()
    builder.attach(NativeView(lambda: router))
    router.push("b")
    batches_after_push = len(native.batches)
    counter.set(99)
    assert len(native.batches) == batches_after_push, "old page Signal still triggered updates after route switch"
    builder.close()


# ----------------------------------------------------------------- TextField


def test_text_field_binding_error_and_validation() -> None:
    field = TextField("", label="问题标题", required=True, placeholder="输入标题")
    assert field.value_signal.value == ""
    assert field.error_signal.value == ""
    err_text = field.children[-1]
    assert err_text.bindings[p.PROP_VISIBLE].value is False
    red = err_text.properties[p.PROP_COLOR]
    assert field.input.bindings[p.PROP_BORDER_COLOR].value != red

    assert field.validate() != ""
    assert field.error_signal.value
    assert err_text.bindings[p.PROP_VISIBLE].value is True
    red_binding_value = field.input.bindings[p.PROP_BORDER_COLOR].value
    assert red_binding_value == p.color("#dc2626")

    # Simulate CHANGE through UiBuilder: value updates and error clears on typing.
    builder, _ = make_builder()
    builder.attach(NativeView(lambda: field))
    input_node = node_for(builder, field.input)
    builder.dispatch(
        UiEvent(type=p.EventType.CHANGE, node=input_node, sequence=1, value="我的问题")
    )
    assert field.value_signal.value == "我的问题"
    assert field.error_signal.value == ""
    assert err_text.bindings[p.PROP_VISIBLE].value is False
    assert field.validate() == ""

    assert field.validate(lambda text: "太短了" if len(text) < 2 else None) == ""
    assert field.validate(lambda _t: "固定错误") == "固定错误"
    builder.close()

    no_clear = TextField("ok", error="旧错误", clear_error_on_change=False)
    no_clear.input.handlers["change"]("new")
    assert no_clear.error_signal.value == "旧错误"


# ----------------------------------------------------------- user_data_dir


def test_user_data_dir_uses_platform_base(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("pywing.paths.sys.platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    d = user_data_dir("com.example.polls")
    assert d == tmp_path / "com.example.polls"
    assert d.is_dir()

    monkeypatch.setattr("pywing.paths.sys.platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    d2 = user_data_dir("polls", create=False)
    assert d2 == tmp_path / "xdg" / "polls"
    assert not d2.exists()

    with pytest.raises(ValueError):
        user_data_dir("a/b")


# ------------------------------------------------------------- sqlite plugin


def test_sqlite_plugin_is_opt_in_for_packaging() -> None:
    assert BUILTIN_PLUGINS["sqlite"] == ("pywing.plugins.sqlite", "sqlite")
    assert plugin_import_targets({}) == []
    assert plugin_import_targets({"sqlite": False}) == []
    assert plugin_import_targets({"sqlite": True}) == ["pywing.plugins.sqlite"]

    instances = load_configured_plugins({"sqlite": True, "fs": False})
    assert len(instances) == 1
    assert isinstance(instances[0], SqlitePlugin)


def test_sqlite_plugin_crud_transactions_and_cascade(tmp_path: Path) -> None:
    db_file = tmp_path / "polls" / "votes.db"
    plugin = SqlitePlugin(db_file, wal=False)
    assert isinstance(plugin.database_path, str)
    plugin.open()
    plugin.executescript(
        """
        CREATE TABLE questions (id INTEGER PRIMARY KEY, question_text TEXT NOT NULL);
        CREATE TABLE choices (
            id INTEGER PRIMARY KEY,
            question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
            choice_text TEXT NOT NULL,
            votes INTEGER NOT NULL DEFAULT 0
        );
        """
    )
    qid = plugin.execute("INSERT INTO questions (question_text) VALUES (?)", ("What's up?",)) or 0
    row = plugin.query_one("SELECT * FROM questions WHERE question_text = ?", ("What's up?",))
    assert row is not None and "id" in row
    qid = int(row["id"])
    plugin.executemany(
        "INSERT INTO choices (question_id, choice_text, votes) VALUES (?, ?, 0)",
        [(qid, "The sky"), (qid, "The ground")],
    )
    assert plugin.scalar("SELECT COUNT(*) FROM choices") == 2

    with plugin.transaction() as conn:
        conn.execute("UPDATE choices SET votes = votes + 1 WHERE choice_text = ?", ("The sky",))
    choice = plugin.query_one("SELECT votes FROM choices WHERE choice_text = ?", ("The sky",))
    assert choice == {"votes": 1}

    with pytest.raises(RuntimeError):
        with plugin.transaction() as conn:
            conn.execute("UPDATE choices SET votes = 999 WHERE choice_text = ?", ("The sky",))
            raise RuntimeError("abort transaction")
    assert plugin.query_one("SELECT votes FROM choices WHERE choice_text = ?", ("The sky",)) == {"votes": 1}

    # Foreign key cascade deletes choices with question.
    plugin.execute("DELETE FROM questions WHERE id = ?", (qid,))
    assert plugin.scalar("SELECT COUNT(*) FROM choices") == 0

    plugin.close()
    plugin.close()  # idempotent
    plugin.open()
    assert plugin.scalar("SELECT COUNT(*) FROM questions") == 0
    plugin.close()


def test_sqlite_default_path_uses_user_data_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("pywing.paths.sys.platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    plugin = SqlitePlugin(app_id="com.example.polls", filename="polls.db")
    assert plugin.database_path == str(tmp_path / "com.example.polls" / "polls.db")
