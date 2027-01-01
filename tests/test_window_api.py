from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import pywing
from pywing.menu import Menu, MenuItem
from pywing.platforms.base import WindowController
from pywing.tray import TrayOptions
from pywing.window_api import (
    get_window,
    install_window_controller,
    reset_window_controller,
)


@pytest.fixture(autouse=True)
def _reset_controller():
    reset_window_controller()
    yield
    reset_window_controller()


def test_get_window_returns_controller_and_delegates_calls() -> None:
    controller = MagicMock(spec=WindowController)
    controller.open.return_value = 9
    controller.get_bounds.return_value = {"x": 1, "y": 2, "width": 300, "height": 200}
    controller.get_title.return_value = "Hello"
    controller.list_windows.return_value = [{"id": 1, "label": "main"}]

    install_window_controller(controller)
    import pywing.window_api as window_api

    assert window_api._controller is controller
    win = get_window()
    assert win is controller
    assert pywing.get_window() is controller

    assert win.open(title="Hi", width=400, height=300) == 9
    controller.open.assert_called_once_with(title="Hi", width=400, height=300)

    win.show(window=9)
    controller.show.assert_called_once_with(window=9)

    win.set_title("New", window=9)
    controller.set_title.assert_called_once_with("New", window=9)

    assert win.get_title(window=9) == "Hello"
    assert win.get_bounds(window=9) == {"x": 1, "y": 2, "width": 300, "height": 200}
    assert win.list_windows() == [{"id": 1, "label": "main"}]

    win.set_close_interception(True, window=9)
    controller.set_close_interception.assert_called_once_with(True, window=9)
    win.resolve_close("req-1", True, window=9)
    controller.resolve_close.assert_called_once_with("req-1", True, window=9)


def test_unbound_controller_raises_until_installed_and_after_reset() -> None:
    with pytest.raises(RuntimeError, match="window is not available"):
        get_window().show()
    with pytest.raises(RuntimeError, match="window is not available"):
        get_window().open(title="X")
    with pytest.raises(RuntimeError, match="window is not available"):
        get_window().set_title("X")

    first = MagicMock(spec=WindowController)
    second = MagicMock(spec=WindowController)
    install_window_controller(first)
    assert get_window() is first

    install_window_controller(second)
    assert get_window() is second
    assert get_window() is not first

    reset_window_controller()
    with pytest.raises(RuntimeError, match="window is not available"):
        get_window().show()


def test_module_does_not_export_ipc_command_installers() -> None:
    import pywing.window_api as window_api

    assert not hasattr(window_api, "install_window_commands")
    assert not hasattr(window_api, "SELF_WINDOW")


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
