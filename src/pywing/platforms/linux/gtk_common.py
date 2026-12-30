# ruff: noqa: E402
from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, WebKit2

from pywing.window import WindowOptions

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.linux")

_TRACE = os.environ.get("PYWING_TRACE") == "1"

_TRACE_OUT = os.environ.get("PYWING_TRACE_OUT")

def _trace(label: str) -> None:
    if not _TRACE:
        return
    line = f"{time.time():.6f} {label}"
    if _TRACE_OUT:
        try:
            with open(_TRACE_OUT, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass
    else:
        print(f"[pywing trace] {line}", flush=True)

def _resolve_asset(path: Path, base_dir: Path) -> Path:
    path = path.expanduser()
    return path if path.is_absolute() else base_dir / path

def _load_pixbuf(path: Path, base_dir: Path, *, size: int | None = None):
    resolved = _resolve_asset(path, base_dir)
    try:
        if size is not None:
            return GdkPixbuf.Pixbuf.new_from_file_at_size(str(resolved), size, size)
        return GdkPixbuf.Pixbuf.new_from_file(str(resolved))
    except GLib.Error:
        logger.warning("image could not be loaded: %s", resolved)
        return None

def _rgba(rgb: tuple[int, int, int] | None) -> Gdk.RGBA:
    color = Gdk.RGBA()
    if rgb is None:
        color.parse("#ffffff")
    else:
        color.parse(f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}")
    return color

@dataclass
class WindowState:
    id: int
    options: WindowOptions
    window: Gtk.Window
    webview: WebKit2.WebView
    content: Gtk.Box
    splash: Gtk.Widget | None = None
    label: str = "main"
    theme: str = "system"
    always_on_top: bool = False
    decorations: bool = True
    resizable: bool = True
    fullscreen: bool = False
    minimized: bool = False
    maximized: bool = False
    focused: bool = False
    min_size: tuple[int, int] | None = None
    max_size: tuple[int, int] | None = None
    icon: str | None = None
    menu_bar: Gtk.MenuBar | None = None
    handlers: list[int] = field(default_factory=list)
    force_close: bool = False
    page_ready: bool = False

class MainThreadDispatcher:
    """Run Python callbacks on the GTK main loop from any thread."""

    def __init__(self) -> None:
        self._callbacks: queue.SimpleQueue = queue.SimpleQueue()

    def schedule(self, callback) -> None:
        self._callbacks.put(callback)
        GLib.idle_add(self._drain)

    def call(self, callback):
        if threading.current_thread() is threading.main_thread():
            return callback()
        box: dict[str, Any] = {}
        done = threading.Event()

        def task() -> None:
            try:
                box["value"] = callback()
            except BaseException as exc:  # noqa: BLE001 — re-raised on caller
                box["error"] = exc
            finally:
                done.set()

        self.schedule(task)
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _drain(self) -> bool:
        while True:
            try:
                callback = self._callbacks.get_nowait()
            except queue.Empty:
                return False
            try:
                callback()
            except Exception:  # noqa: BLE001 — one callback must not stop GTK
                logger.exception("main-thread callback failed")
        return False
