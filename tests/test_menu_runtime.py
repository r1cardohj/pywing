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
