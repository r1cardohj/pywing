"""Cross-platform tests for static MenuItem.checked (slice 2 of #57)."""

from __future__ import annotations

from pywing.menu import Menu, MenuItem


def test_checked_defaults_to_false_and_keeps_positional_order() -> None:
    sub = Menu((MenuItem("quit", "Quit", action="quit"),))
    item = MenuItem("file", "File", None, True, sub, "Alt+F", True)
    assert item.accelerator == "Alt+F"
    assert item.checked is True
    assert item.submenu is sub
    assert item.action is None
    assert item.enabled is True


def test_checked_true_and_false_leaves() -> None:
    checked = MenuItem("wrap", "Wrap", action="show", checked=True)
    unchecked = MenuItem("wrap", "Wrap", action="show")
    assert checked.checked is True
    assert unchecked.checked is False
