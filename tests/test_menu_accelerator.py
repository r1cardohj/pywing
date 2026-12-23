"""Cross-platform tests for the MenuItem.accelerator display hint (slice 1 of #57)."""

from __future__ import annotations

import pytest

from pywing.menu import Menu, MenuItem, menu_display_label


def test_accelerator_defaults_to_none_and_keeps_positional_order() -> None:
    sub = Menu((MenuItem("quit", "Quit", action="quit"),))
    item = MenuItem("file", "File", None, True, sub)
    assert item.accelerator is None
    assert item.submenu is sub


def test_accelerator_is_stripped_and_empty_becomes_none() -> None:
    assert MenuItem("s", "Save", accelerator="  Ctrl+S ").accelerator == "Ctrl+S"
    assert MenuItem("s", "Save", accelerator="").accelerator is None
    assert MenuItem("s", "Save", accelerator="   ").accelerator is None
    assert MenuItem("s", "Save", accelerator="⌘S").accelerator == "⌘S"


@pytest.mark.parametrize("bad", ["Ctrl+\tS", "a\x00b", "Ctrl+S\rX"])
def test_accelerator_rejects_control_characters(bad: str) -> None:
    with pytest.raises(ValueError, match="accelerator"):
        MenuItem("s", "Save", accelerator=bad)


def test_menu_display_label_leaf_and_submenu() -> None:
    leaf = MenuItem("s", "Save", action="quit", accelerator="Ctrl+S")
    assert menu_display_label(leaf) == "Save\tCtrl+S"
    assert menu_display_label(leaf, separator="    ") == "Save    Ctrl+S"
    plain = MenuItem("o", "Open")
    assert menu_display_label(plain) == "Open"
    parent = MenuItem("file", "File", submenu=Menu((leaf,)), accelerator="Alt+F")
    assert menu_display_label(parent) == "File"
