from __future__ import annotations

from pauri.commands import CommandRegistry
from pauri.menu import Menu, MenuItem
from pauri.tray import TrayOptions
from pauri.window_api import install_window_commands


def test_install_window_commands() -> None:
    reg = CommandRegistry()
    install_window_commands(reg)
    names = set(reg.names())
    assert {"show_window", "hide_window", "quit_app", "open_window"} <= names
    # idempotent
    install_window_commands(reg)
    assert len(reg.names()) == 4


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
