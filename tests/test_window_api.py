from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pywing.commands import CommandRegistry, call_command
from pywing.menu import Menu, MenuItem
from pywing.tray import TrayOptions
from pywing.window_api import (
    install_window_commands,
    install_window_controller,
    reset_window_controller,
)


@pytest.fixture(autouse=True)
def _reset_controller():
    reset_window_controller()
    yield
    reset_window_controller()


def test_install_window_commands() -> None:
    reg = CommandRegistry()
    install_window_commands(reg)
    names = set(reg.names())
    assert {"show_window", "hide_window", "quit_app", "open_window"} <= names
    assert {
        "window_open",
        "window_show",
        "window_set_title",
        "window_get_bounds",
        "window_set_fullscreen",
        "window_set_decorations",
        "window_set_always_on_top",
        "window_set_theme",
        "window_set_icon",
        "window_focus",
        "window_list",
        "window_current_monitor",
        "window_primary_monitor",
        "window_available_monitors",
    } <= names
    # idempotent
    count = len(reg.names())
    install_window_commands(reg)
    assert len(reg.names()) == count


def test_window_commands_delegate_to_controller() -> None:
    controller = MagicMock()
    controller.open.return_value = 9
    controller.get_bounds.return_value = {"x": 1, "y": 2, "width": 300, "height": 200}
    controller.get_title.return_value = "Hello"
    controller.get_min_size.return_value = {"width": 100, "height": 80}
    controller.get_max_size.return_value = {"width": 0, "height": 0}
    controller.get_theme.return_value = "dark"
    controller.is_minimized.return_value = False
    controller.is_maximized.return_value = True
    controller.is_fullscreen.return_value = False
    controller.has_decorations.return_value = True
    controller.is_resizable.return_value = False
    controller.is_always_on_top.return_value = True
    controller.is_focused.return_value = False
    controller.is_visible.return_value = True
    controller.get_label.return_value = "main"
    controller.get_info.return_value = {"id": 1}
    controller.list_windows.return_value = [{"id": 1}]
    controller.get_position.return_value = {"x": 1, "y": 2}
    controller.get_size.return_value = {"width": 300, "height": 200}
    monitor = {
        "name": "DISPLAY1",
        "position": {"x": 0, "y": 0},
        "size": {"width": 1920, "height": 1080},
        "work_area": {
            "position": {"x": 0, "y": 0},
            "size": {"width": 1920, "height": 1040},
        },
        "scale_factor": 1.0,
    }
    controller.current_monitor.return_value = monitor
    controller.primary_monitor.return_value = monitor
    controller.available_monitors.return_value = [monitor]
    install_window_controller(controller)

    reg = CommandRegistry()
    install_window_commands(reg)

    assert call_command(reg, "window_open", {"title": "Hi", "width": 400}) == 9
    controller.open.assert_called_once()
    kwargs = controller.open.call_args.kwargs
    assert kwargs["title"] == "Hi"
    assert kwargs["width"] == 400
    assert kwargs["height"] == 480
    assert kwargs["theme"] == "system"
    assert kwargs["resizable"] is True
    assert kwargs["decorations"] is True
    assert kwargs["always_on_top"] is False
    assert kwargs["fullscreen"] is False

    assert call_command(reg, "window_show", {"window": 9}) == "ok"
    controller.show.assert_called_with(window=9)
    assert call_command(reg, "window_focus", {"window": "main"}) == "ok"
    controller.focus.assert_called_with(window="main")
    assert call_command(reg, "window_set_title", {"title": "New", "window": 9}) == "ok"
    controller.set_title.assert_called_with("New", window=9)
    assert call_command(reg, "window_get_title", {"window": 9}) == "Hello"
    assert call_command(reg, "window_get_bounds", {"window": 9}) == {
        "x": 1,
        "y": 2,
        "width": 300,
        "height": 200,
    }
    assert call_command(
        reg, "window_set_bounds", {"x": 10, "width": 500, "window": 9}
    ) == "ok"
    controller.set_bounds.assert_called_with(
        x=10, y=None, width=500, height=None, window=9
    )
    assert call_command(reg, "window_set_position", {"x": 5, "y": 6}) == "ok"
    controller.set_position.assert_called_with(5, 6, window=None)
    assert call_command(reg, "window_set_size", {"width": 640, "height": 480}) == "ok"
    controller.set_size.assert_called_with(640, 480, window=None)
    assert call_command(reg, "window_set_min_size", {"width": 200, "height": 120}) == "ok"
    controller.set_min_size.assert_called_with(200, 120, window=None)
    assert call_command(reg, "window_set_max_size", {"width": 900, "height": 700}) == "ok"
    controller.set_max_size.assert_called_with(900, 700, window=None)
    assert call_command(reg, "window_minimize", {}) == "ok"
    controller.minimize.assert_called_with(window=None)
    assert call_command(reg, "window_maximize", {}) == "ok"
    controller.maximize.assert_called_with(window=None)
    assert call_command(reg, "window_restore", {}) == "ok"
    controller.restore.assert_called_with(window=None)
    assert call_command(reg, "window_set_fullscreen", {"fullscreen": True}) == "ok"
    controller.set_fullscreen.assert_called_with(True, window=None)
    assert call_command(reg, "window_set_decorations", {"decorations": False}) == "ok"
    controller.set_decorations.assert_called_with(False, window=None)
    assert call_command(reg, "window_set_resizable", {"resizable": False}) == "ok"
    controller.set_resizable.assert_called_with(False, window=None)
    assert call_command(reg, "window_set_always_on_top", {"always_on_top": True}) == "ok"
    controller.set_always_on_top.assert_called_with(True, window=None)
    assert call_command(reg, "window_set_theme", {"theme": "dark"}) == "ok"
    controller.set_theme.assert_called_with("dark", window=None)
    assert call_command(reg, "window_set_icon", {"icon": "/tmp/icon.png"}) == "ok"
    controller.set_icon.assert_called_with("/tmp/icon.png", window=None)
    assert call_command(reg, "window_set_icon", {}) == "ok"
    controller.set_icon.assert_called_with(None, window=None)
    assert call_command(reg, "window_list", {}) == [{"id": 1}]
    assert call_command(reg, "window_get_info", {}) == {"id": 1}
    assert call_command(reg, "window_get_label", {}) == "main"
    assert call_command(reg, "window_get_position", {}) == {"x": 1, "y": 2}
    assert call_command(reg, "window_get_size", {}) == {"width": 300, "height": 200}
    assert call_command(reg, "window_get_min_size", {}) == {"width": 100, "height": 80}
    assert call_command(reg, "window_get_max_size", {}) == {"width": 0, "height": 0}
    assert call_command(reg, "window_is_minimized", {}) is False
    assert call_command(reg, "window_is_maximized", {}) is True
    assert call_command(reg, "window_is_fullscreen", {}) is False
    assert call_command(reg, "window_has_decorations", {}) is True
    assert call_command(reg, "window_is_resizable", {}) is False
    assert call_command(reg, "window_is_always_on_top", {}) is True
    assert call_command(reg, "window_get_theme", {}) == "dark"
    assert call_command(reg, "window_is_focused", {}) is False
    assert call_command(reg, "window_is_visible", {}) is True
    assert call_command(reg, "window_current_monitor", {"window": 9}) == monitor
    controller.current_monitor.assert_called_with(window=9)
    assert call_command(reg, "window_primary_monitor", {}) == monitor
    controller.primary_monitor.assert_called_with()
    assert call_command(reg, "window_available_monitors", {}) == [monitor]
    controller.available_monitors.assert_called_with()


def test_window_close_and_close_interception_commands() -> None:
    import asyncio
    import inspect

    async def run() -> None:
        controller = MagicMock()
        install_window_controller(controller)
        reg = CommandRegistry()
        install_window_commands(reg)
        install_window_commands(reg)

        assert call_command(reg, "window_close", {}) == "ok"
        controller.close.assert_called_with(window=None, force=False)
        assert call_command(reg, "window_close", {"window": 7, "force": True}) == "ok"
        controller.close.assert_called_with(window=7, force=True)

        for name in ("window_set_close_interception", "window_close_decision"):
            handler = reg.get(name)
            assert handler is not None and inspect.iscoroutinefunction(handler)

        enabled = await call_command(
            reg, "window_set_close_interception", {"enabled": True}
        )
        assert enabled == "ok"
        controller.set_close_interception.assert_called_with(True, window=None)
        decision = await call_command(
            reg,
            "window_close_decision",
            {"request_id": "abc", "allow": True, "window": 5},
        )
        assert decision == "ok"
        controller.resolve_close.assert_called_with("abc", True, window=5)

        controller.reset_mock()
        ignored = await call_command(
            reg, "window_close_decision", {"request_id": "", "allow": True}
        )
        assert ignored == "ok"
        controller.resolve_close.assert_not_called()

    asyncio.run(run())


def test_legacy_window_commands_still_work() -> None:
    controller = MagicMock()
    install_window_controller(controller)
    reg = CommandRegistry()
    install_window_commands(reg)
    assert call_command(reg, "show_window", {}) == "ok"
    controller.show.assert_called_with()
    assert call_command(reg, "hide_window", {}) == "ok"
    controller.hide.assert_called_with()
    assert call_command(reg, "quit_app", {}) == "ok"
    controller.quit.assert_called_with()
    assert call_command(reg, "open_window", {"title": "Second"}) == "ok"
    controller.open.assert_called_with(title="Second", width=720, height=480, url=None)


def test_menu_tray_defaults() -> None:
    menu = Menu.tray_default()
    labels = [i.label for i in menu.items if isinstance(i, MenuItem)]
    assert labels == ["Show", "Hide", "Quit"]
    tray = TrayOptions(tooltip="x")
    assert tray.tooltip == "x"


def test_menu_submenu_model() -> None:
    nested = Menu((MenuItem("show", "Show", action="show"),))
    root = Menu((MenuItem("window", "Window", submenu=nested),))
    item = root.items[0]
    assert isinstance(item, MenuItem)
    assert item.submenu is nested
    assert item.submenu.items[0].label == "Show"
