"""Shared constants for pauri dev ↔ app process communication."""

from __future__ import annotations

import os
from pathlib import Path

# win32con.WM_APP == 0x8000
WM_PAURI_RELOAD_UI = 0x8000 + 2
WM_PAURI_IPC_REPLY = 0x8000 + 3
DEV_DIR_NAME = ".pauri-dev"
HWND_FILE_NAME = "hwnd"

_UI_SUFFIXES = {
    ".html",
    ".htm",
    ".css",
    ".js",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".json",
    ".map",
}
_PY_SUFFIXES = {".py", ".toml"}


def is_dev_mode() -> bool:
    return os.environ.get("PAURI_DEV") == "1"


def dev_dir(root: Path) -> Path:
    return root / DEV_DIR_NAME


def hwnd_path(root: Path) -> Path:
    return dev_dir(root) / HWND_FILE_NAME


def classify_change(path: Path, root: Path) -> str | None:
    """Return 'ui', 'python', or None if the change should be ignored."""
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:
        return None

    if DEV_DIR_NAME in rel.parts:
        return None

    suffix = path.suffix.lower()
    parts = rel.parts

    # Backend package (Tauri-like src-pauri)
    if parts and parts[0] == "src-pauri":
        if suffix in _PY_SUFFIXES or path.name == "pauri.toml":
            return "python"
        return None

    # Frontend package (Tauri-like src/) — never treat as python
    if parts and parts[0] == "src":
        if suffix in _UI_SUFFIXES or suffix == "":
            return "ui"
        return "ui" if suffix in {".html", ".css", ".js"} else None

    # Legacy ui/
    if parts and parts[0] == "ui":
        return "ui"

    if path.name == "pauri.toml" or path.name == "package.json":
        return "python" if path.name == "pauri.toml" else "ui"

    if suffix in _UI_SUFFIXES:
        return "ui"
    if suffix in _PY_SUFFIXES:
        return "python"
    return None


def write_hwnd(root: Path, hwnd: int) -> None:
    folder = dev_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    hwnd_path(root).write_text(str(int(hwnd)), encoding="utf-8")


def clear_dev_state(root: Path) -> None:
    path = hwnd_path(root)
    if path.is_file():
        try:
            path.unlink()
        except OSError:
            pass


def request_ui_reload(root: Path, *, retries: int = 40, delay_s: float = 0.05) -> bool:
    """Post WM_PAURI_RELOAD_UI to the running app window. Returns True on success."""
    import time

    import win32gui

    path = hwnd_path(root)
    for _ in range(retries):
        if path.is_file():
            try:
                hwnd = int(path.read_text(encoding="utf-8").strip())
            except ValueError:
                hwnd = 0
            if hwnd and win32gui.IsWindow(hwnd):
                win32gui.PostMessage(hwnd, WM_PAURI_RELOAD_UI, 0, 0)
                return True
        time.sleep(delay_s)
    return False
