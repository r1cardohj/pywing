"""Tests for runtime menu updates (set_checked / set_enabled, slice 3 of #57)."""

from __future__ import annotations

import pytest

from pywing import App, Menu, MenuItem
from pywing.commands import CommandRegistry, call_command
from pywing.menu import set_checked, set_enabled
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_commands,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.testing import MockRuntime


@pytest.fixture(autouse=True)
def _clean_menu_controller():
    reset_menu_controller()
    yield
    reset_menu_controller()


def _fake_runtime():
    state: dict[str, dict[str, bool]] = {
        "wrap": {"checked": True, "enabled": True},
        "minimap": {"checked": False, "enabled": True},
    }
    ui_calls: list[str] = []

    def run_on_ui(fn):
        ui_calls.append("ui")
        return fn()

    def apply_checked(item_id: str, checked: bool) -> bool:
        if item_id not in state:
            return False
        state[item_id]["checked"] = checked
        return True

    def apply_enabled(item_id: str, enabled: bool) -> bool:
        if item_id not in state:
            return False
        state[item_id]["enabled"] = enabled
        return True

    ctrl = RuntimeMenuController(run_on_ui, apply_checked, apply_enabled)
    return ctrl, state, ui_calls


def test_runtime_menu_calls_require_running_controller() -> None:
    with pytest.raises(RuntimeError, match="menu is not available"):
        set_checked("wrap", False)
    with pytest.raises(RuntimeError, match="menu is not available"):
        set_enabled("wrap", False)


def test_runtime_controller_updates_and_reports_missing_items() -> None:
    ctrl, state, ui_calls = _fake_runtime()
    install_menu_controller(ctrl)

    assert set_checked("wrap", False) is True
    assert state["wrap"]["checked"] is False
    assert set_checked("wrap", True) is True
    assert state["wrap"]["checked"] is True
    assert set_enabled("minimap", False) is True
    assert state["minimap"]["enabled"] is False

    # Unknown ids return False rather than raising.
    assert set_checked("missing", True) is False
    assert set_enabled("missing", True) is False
    assert len(ui_calls) == 5  # every mutation ran through the UI dispatcher

    for bad in ("", "   ", None, 123):
        with pytest.raises(ValueError):
            set_checked(bad, True)  # type: ignore[arg-type]


def test_menu_commands_register_on_app_prepare_and_dispatch() -> None:
    ctrl, state, _ = _fake_runtime()
    install_menu_controller(ctrl)

    reg = CommandRegistry()
    install_menu_commands(reg)
    count = len(reg.names())
    install_menu_commands(reg)  # idempotent
    assert len(reg.names()) == count
    assert {"menu_set_checked", "menu_set_enabled"} <= set(reg.names())

    assert call_command(reg, "menu_set_checked", {"item_id": "minimap", "checked": True}) is True
    assert state["minimap"]["checked"] is True
    assert call_command(reg, "menu_set_enabled", {"item_id": "minimap", "enabled": False}) is True
    assert state["minimap"]["enabled"] is False

    app = App(
        base_dir=".",
        registry=CommandRegistry(),
        menu=Menu((MenuItem("view", "View", submenu=Menu((MenuItem("wrap", "Wrap"),)),)),),
        splash=False,
        tray=False,
    )
    app.prepare()
    assert app.registry.get("menu_set_checked") is not None
    assert app.registry.get("menu_set_enabled") is not None


def test_menu_commands_work_over_mock_runtime_ipc() -> None:
    ctrl, state, _ = _fake_runtime()
    install_menu_controller(ctrl)
    app = App(
        base_dir=".",
        registry=CommandRegistry(),
        menu=Menu((MenuItem("view", "View", submenu=Menu((MenuItem("wrap", "Wrap"),)),)),),
        splash=False,
        tray=False,
    )
    with MockRuntime(app=app) as runtime:
        assert runtime.invoke("menu_set_checked", {"item_id": "wrap", "checked": False}) is True
        assert runtime.invoke("menu_set_enabled", {"item_id": "wrap", "enabled": False}) is True
        assert runtime.invoke("menu_set_checked", {"item_id": "nope", "checked": False}) is False
    assert state["wrap"] == {"checked": False, "enabled": False}


def test_popup_normalization_and_validation() -> None:
    from pywing.menu_api import normalize_popup_items

    items = [
        {"id": "open", "label": "Open", "action": "quit", "accelerator": "Ctrl+O"},
        None,
        {
            "id": "sub",
            "label": "More",
            "submenu": [{"id": "child", "label": "Child", "checked": True, "enabled": False}],
        },
    ]
    model = normalize_popup_items(items)
    assert len(model.items) == 3 and model.items[1] is None
    open_item = model.items[0]
    assert open_item is not None
    # action is forcibly stripped so popup never runs built-in or custom actions.
    assert open_item.action is None
    assert open_item.accelerator == "Ctrl+O"
    parent = model.items[2]
    assert parent is not None and parent.submenu is not None and parent.action is None
    child = parent.submenu.items[0]
    assert child is not None and child.id == "child" and child.action is None
    assert child.checked is True and child.enabled is False

    # Passing a Menu instance also strips actions.
    menu_model = Menu((MenuItem("a", "A", action="quit"),))
    normalized = normalize_popup_items(menu_model)
    assert normalized.items[0] is not None and normalized.items[0].action is None

    bad_cases = [
        [],
        "not a list",
        [{"id": "", "label": "Empty id"}],
        [{"id": "  ", "label": "Blank id"}],
        [{"id": "x"}, {"id": "x", "label": "Dup"}],
        [{"id": "p", "label": "P", "submenu": [{"id": "x", "label": "X"}, {"id": "x", "label": "X2"}]}],
        [{"id": "p", "label": "P", "submenu": []}],
        [123],
    ]
    for bad in bad_cases:
        with pytest.raises(ValueError):
            normalize_popup_items(bad)


def test_popup_coordinate_validation_and_dispatch() -> None:
    from pywing.menu_api import popup_menu

    seen: list[tuple[object, float | None, float | None]] = []

    def apply_popup(model, x, y):
        seen.append((model, x, y))
        return "picked"

    ctrl = RuntimeMenuController(lambda fn: fn(), lambda *_: True, lambda *_: True, apply_popup)
    install_menu_controller(ctrl)

    assert popup_menu([{"id": "ok", "label": "OK"}], x=10, y=20.5) == "picked"
    assert popup_menu([{"id": "ok", "label": "OK"}]) == "picked"
    assert seen[0][1:] == (10.0, 20.5)
    assert seen[1][1:] == (None, None)

    for bad_coords in ({"x": 10}, {"y": 10}, {"x": float("nan"), "y": 1}, {"x": "5", "y": 1}):
        with pytest.raises(ValueError):
            popup_menu([{"id": "ok", "label": "OK"}], **bad_coords)


def test_popup_unsupported_platform_raises_notsupported_and_ipc() -> None:
    from pywing.menu_api import popup_menu
    from pywing.platforms.capabilities import NotSupportedError

    # Default controller without apply_popup (macOS / Linux in this slice).
    ctrl = RuntimeMenuController(lambda fn: fn(), lambda *_: True, lambda *_: True)
    install_menu_controller(ctrl)
    with pytest.raises(NotSupportedError, match="popup menus are not supported"):
        popup_menu([{"id": "a", "label": "A"}])

    reg = CommandRegistry()
    install_menu_commands(reg)
    with pytest.raises(NotSupportedError):
        call_command(reg, "menu_popup", {"items": [{"id": "a", "label": "A"}]})

    # With a popup-capable controller (Windows host), menu_popup IPC returns id/None.
    apply_fn = lambda _model, _x, _y: None  # noqa: E731 - simulates Esc dismissal
    install_menu_controller(
        RuntimeMenuController(lambda fn: fn(), lambda *_: True, lambda *_: True, apply_fn)
    )
    assert call_command(reg, "menu_popup", {"items": [{"id": "a", "label": "A"}]}) is None


def test_popup_platform_coordinate_helpers_and_run_popup_dispatch() -> None:
    from pywing.menu_api import gtk_root_position, ns_view_location

    assert ns_view_location(10, 20, 100, is_flipped=True) == (10.0, 20.0)
    assert ns_view_location(10, 20, 100, is_flipped=False) == (10.0, 80.0)
    assert gtk_root_position(10, 20, 100, 200, scale=2) == (120, 240, True)
    assert gtk_root_position(10.25, 20, 100, 200, scale=1) == (110, 220, True)

    from pywing.menu_api import popup_menu

    calls: list[str] = []
    ctrl = RuntimeMenuController(
        lambda fn: (_ for _ in ()).throw(AssertionError("run_on_ui must not run popup")),
        lambda *_: True,
        lambda *_: True,
        apply_popup=lambda _m, _x, _y: "ok",
        run_popup=lambda fn: (calls.append("run_popup") or fn()),
    )
    install_menu_controller(ctrl)
    assert popup_menu([{"id": "ok", "label": "OK"}]) == "ok"
    assert calls == ["run_popup"]
