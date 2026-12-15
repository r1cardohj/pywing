from __future__ import annotations

import sys

import pytest

from pywing.menu import Menu, MenuItem

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 menus only")


def test_build_menu_bar_with_submenu() -> None:
    from pywing.platforms.win.native_menu import build_menu_bar

    menu = Menu(
        (
            MenuItem(
                "window",
                "Window",
                submenu=Menu(
                    (
                        MenuItem("show", "Show", action="show"),
                        MenuItem("hide", "Hide", action="hide"),
                    )
                ),
            ),
            MenuItem("quit", "Quit", action="quit"),
        )
    )
    native = build_menu_bar(menu, start_id=9000)
    try:
        assert native.handle
        # Only leaf actions get command ids.
        labels = {item.label for item in native.id_map.values()}
        assert labels == {"Show", "Hide", "Quit"}
        assert all(item.submenu is None for item in native.id_map.values())
    finally:
        native.destroy()
