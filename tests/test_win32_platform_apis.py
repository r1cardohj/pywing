"""Every win32gui/win32con attribute used by the Windows backend must exist.

pywin32 does not expose every Win32 API (IsZoomed was a real miss), so this
catches attribute typos and missing wrappers before they reach a running app.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

import pywing

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_win32gui_and_win32con_names_exist() -> None:
    import win32con
    import win32gui

    root = Path(pywing.__file__).parent / "platforms" / "win"
    missing: list[str] = []
    modules = {"win32gui": win32gui, "win32con": win32con}
    for path in sorted(root.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for module_name, module in modules.items():
            pattern = rf"\b{module_name}\.([A-Za-z_][A-Za-z0-9_]*)"
            for name in sorted(set(re.findall(pattern, text))):
                if not hasattr(module, name):
                    missing.append(f"{path.name}: {module_name}.{name}")
    assert not missing, "Missing pywin32 attributes:\n" + "\n".join(missing)


def test_default_window_icon_is_valid_ico() -> None:
    from pywing.fastbuild.winapp import default_windows_icon
    from pywing.platforms.win.win32_window import (
        default_window_icon,
        destroy_icon,
        load_window_icon,
    )

    icon = default_window_icon()
    assert icon.is_file()
    assert icon == default_windows_icon()
    hicon = load_window_icon(icon)
    assert hicon
    destroy_icon(hicon)
