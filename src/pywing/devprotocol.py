"""Shared constants for pywing dev ↔ app process communication."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

DEV_DIR_NAME = ".pywing-dev"
HWND_FILE_NAME = "hwnd"
RELOAD_FILE_NAME = "reload"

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
    return os.environ.get("PYWING_DEV") == "1"


def dev_dir(root: Path) -> Path:
    return root / DEV_DIR_NAME


def hwnd_path(root: Path) -> Path:
    return dev_dir(root) / HWND_FILE_NAME


def reload_marker_path(root: Path) -> Path:
    return dev_dir(root) / RELOAD_FILE_NAME


def reload_socket_path(root: Path) -> Path:
    # AF_UNIX paths are short on macOS (104 bytes); don't nest them under a
    # potentially deep project path. Hashing also avoids leaking path text.
    digest = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return Path(tempfile.gettempdir()) / f"pywing-{uid}-{digest}.sock"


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

    # Backend package (Tauri-like src-pywing)
    if parts and parts[0] == "src-pywing":
        if suffix in _PY_SUFFIXES or path.name == "pywing.toml":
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

    if path.name == "pywing.toml" or path.name == "package.json":
        return "python" if path.name == "pywing.toml" else "ui"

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
    for path in (hwnd_path(root), reload_socket_path(root), reload_marker_path(root)):
        if path.exists() or path.is_socket():
            try:
                path.unlink()
            except OSError:
                pass


def request_ui_reload(root: Path, *, retries: int = 40, delay_s: float = 0.05) -> bool:
    """Ask the running app to reload its UI through the backend's channel."""
    if sys.platform == "win32":
        path = hwnd_path(root)
        for _ in range(max(1, int(retries))):
            if path.is_file():
                try:
                    hwnd = int(path.read_text(encoding="utf-8").strip())
                except ValueError:
                    hwnd = 0
                if hwnd > 0:
                    marker = reload_marker_path(root)
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_text(str(time.time()), encoding="utf-8")
                    return True
            time.sleep(delay_s)
        return False
    if sys.platform == "darwin":
        from pywing.platforms.mac.dev import request_ui_reload as impl

        return impl(root, retries=retries, delay_s=delay_s)
    if sys.platform.startswith("linux"):
        from pywing.platforms.linux.dev import request_ui_reload as impl

        return impl(root, retries=retries, delay_s=delay_s)
    raise NotImplementedError(f"dev reload is not implemented for {sys.platform}")
