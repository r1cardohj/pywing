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


def test_win32_menu_label_shows_hint_but_item_label_stays_clean(monkeypatch) -> None:
    import pywing.platforms.win.native_menu as nm

    appended: list[str] = []
    handles = iter(range(50000, 50050))
    monkeypatch.setattr(nm.win32gui, "CreateMenu", lambda: next(handles))
    monkeypatch.setattr(nm.win32gui, "CreatePopupMenu", lambda: next(handles))
    monkeypatch.setattr(
        nm.win32gui,
        "AppendMenu",
        lambda _h, _flags, _cmd, text: appended.append(text),
    )
    monkeypatch.setattr(nm.win32gui, "DestroyMenu", lambda _h: True)

    save = MenuItem("save", "Save", action="quit", accelerator="Ctrl+S")
    model = Menu(
        (
            MenuItem(
                "file",
                "File",
                submenu=Menu((save, None, MenuItem("open", "Open", action="show"))),
            ),
        )
    )
    native = nm.build_menu_bar(model)
    try:
        assert "Save\tCtrl+S" in appended
        assert "Open" in appended
        saved = next(item for item in native.id_map.values() if item.id == "save")
        assert saved.label == "Save"
        assert saved.accelerator == "Ctrl+S"
    finally:
        native.destroy()


def test_real_win32_menu_checked_and_unchecked_flags() -> None:
    import win32con
    import win32gui

    from pywing.platforms.win.native_menu import build_menu_bar

    model = Menu(
        (
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    (
                        MenuItem("minimap", "Minimap", action="show", checked=True),
                        MenuItem("wrap", "Word Wrap", action="show"),
                        MenuItem(
                            "locked", "Locked", action="show", checked=True, enabled=False
                        ),
                    )
                ),
            ),
        )
    )
    native = build_menu_bar(model)
    try:
        sub = win32gui.GetSubMenu(native.handle, 0)
        s_minimap = win32gui.GetMenuState(sub, 0, win32con.MF_BYPOSITION)
        s_wrap = win32gui.GetMenuState(sub, 1, win32con.MF_BYPOSITION)
        s_locked = win32gui.GetMenuState(sub, 2, win32con.MF_BYPOSITION)
        assert s_minimap & win32con.MF_CHECKED
        assert not (s_wrap & win32con.MF_CHECKED)
        assert s_locked & win32con.MF_CHECKED
        assert s_locked & win32con.MF_GRAYED
    finally:
        native.destroy()


def test_item_locations_point_to_owning_submenu_and_command_id() -> None:
    import win32con
    import win32gui

    from pywing.platforms.win.native_menu import build_menu_bar

    leaf = MenuItem("wrap", "Word Wrap", action="show")
    model = Menu(
        (MenuItem("view", "View", submenu=Menu((leaf, None, MenuItem("open", "Open", action="show")))),)
    )
    native = build_menu_bar(model)
    try:
        hmenu, cmd = native.item_locations["wrap"]
        assert hmenu != native.handle  # points to the nested submenu HMENU
        assert hmenu == win32gui.GetSubMenu(native.handle, 0)
        assert native.id_map[cmd] is leaf
        state = win32gui.GetMenuState(hmenu, cmd, win32con.MF_BYCOMMAND)
        assert state != -1
    finally:
        native.destroy()
