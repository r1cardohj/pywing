"""Linux (GTK 3 / WebKitGTK) implementations of the capability services."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pywing.platforms.capabilities import (
    PlatformServices,
    SecondInstanceCallback,
)
from pywing.platforms.linux.shortcuts import LinuxGlobalShortcutService

logger = logging.getLogger("pywing.linux.capabilities")


def _add_filters(dialog: Any, filters: list[dict[str, Any]] | None) -> None:
    if not filters:
        return
    gi = __import__("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    for item in filters:
        ext_filter = Gtk.FileFilter()
        ext_filter.set_name(str(item.get("name") or "Files"))
        exts = [str(e).strip().lstrip("*.") for e in item.get("extensions", []) or []]
        if exts:
            for ext in exts:
                if ext:
                    ext_filter.add_pattern(f"*.{ext}")
        else:
            ext_filter.add_pattern("*")
        dialog.add_filter(ext_filter)


class LinuxDialogService:
    def __init__(
        self,
        call_on_main: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], Any],
    ) -> None:
        self._call_on_main = call_on_main
        self._resolve_window = resolve_window

    def _dialog(self, parent: Any, title: str, action: Any):
        from gi.repository import Gtk

        return Gtk.FileChooserDialog(
            title=title,
            transient_for=parent,
            action=action,
        )

    def _prepare(self, dialog: Any, default_path: str | None) -> None:
        from gi.repository import Gtk

        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK,
        )
        if default_path:
            if os.path.isdir(default_path):
                dialog.set_current_folder(default_path)
            else:
                parent = os.path.dirname(default_path)
                if parent and os.path.isdir(parent):
                    dialog.set_current_folder(parent)
                name = os.path.basename(default_path)
                if name and hasattr(dialog, "set_current_name"):
                    dialog.set_current_name(name)

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        def run() -> list[str]:
            from gi.repository import Gtk

            parent = self._resolve_window(window)
            dialog = self._dialog(parent, title or "Open File", Gtk.FileChooserAction.OPEN)
            try:
                self._prepare(dialog, default_path)
                dialog.set_select_multiple(True)
                _add_filters(dialog, filters)
                if dialog.run() != Gtk.ResponseType.OK:
                    return []
                return [str(path) for path in (dialog.get_filenames() or [])]
            finally:
                dialog.destroy()

        return self._call_on_main(run)

    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            from gi.repository import Gtk

            parent = self._resolve_window(window)
            dialog = self._dialog(parent, title or "Open File", Gtk.FileChooserAction.OPEN)
            try:
                self._prepare(dialog, default_path)
                dialog.set_select_multiple(False)
                _add_filters(dialog, filters)
                if dialog.run() != Gtk.ResponseType.OK:
                    return None
                return dialog.get_filename()
            finally:
                dialog.destroy()

        return self._call_on_main(run)

    def save_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            from gi.repository import Gtk

            parent = self._resolve_window(window)
            dialog = self._dialog(parent, title or "Save File", Gtk.FileChooserAction.SAVE)
            try:
                self._prepare(dialog, default_path)
                dialog.set_do_overwrite_confirmation(True)
                _add_filters(dialog, filters)
                if dialog.run() != Gtk.ResponseType.OK:
                    return None
                return dialog.get_filename()
            finally:
                dialog.destroy()

        return self._call_on_main(run)

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        def run() -> str | None:
            from gi.repository import Gtk

            parent = self._resolve_window(window)
            dialog = self._dialog(
                parent, title or "Select Folder", Gtk.FileChooserAction.SELECT_FOLDER
            )
            try:
                self._prepare(dialog, default_path)
                if dialog.run() != Gtk.ResponseType.OK:
                    return None
                return dialog.get_filename()
            finally:
                dialog.destroy()

        return self._call_on_main(run)


class LinuxClipboardService:
    def __init__(self, call_on_main: Callable[[Callable[[], Any]], Any]) -> None:
        self._call_on_main = call_on_main

    def read_text(self) -> str:
        def run() -> str:
            from gi.repository import Gdk, Gtk

            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            value = clipboard.wait_for_text()
            return str(value or "")

        return self._call_on_main(run)

    def write_text(self, text: str) -> None:
        def run() -> None:
            from gi.repository import Gdk, Gtk

            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            clipboard.set_text(text, -1)
            clipboard.store()

        self._call_on_main(run)


class LinuxNotificationService:
    def __init__(self, call_on_main: Callable[[Callable[[], Any]], Any]) -> None:
        self._call_on_main = call_on_main
        self._initialized = False

    def send(self, title: str, body: str = "") -> None:
        def run() -> None:
            try:
                import gi

                gi.require_version("Notify", "0.7")
                from gi.repository import Notify

                if not self._initialized:
                    Notify.init("pywing")
                    self._initialized = True
                notification = Notify.Notification.new(title or "", body or "", None)
                notification.show()
            except Exception:  # noqa: BLE001 — libnotify may not be installed
                logger.warning("Linux notifications unavailable (install libnotify)")

        try:
            self._call_on_main(run)
        except Exception:  # noqa: BLE001
            logger.warning("Linux notifications unavailable", exc_info=True)


class LinuxSingleInstanceService:
    """POSIX lock file + Unix socket single-instance channel."""

    def __init__(self) -> None:
        self._lock_file: Any = None
        self._listener: Any = None
        self._socket_path: str | None = None

    @staticmethod
    def _paths(app_id: str) -> tuple[Path, str]:
        digest = hashlib.sha1(app_id.encode("utf-8")).hexdigest()[:16]
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        base = Path(runtime) if runtime and Path(runtime).is_dir() else Path("/tmp")
        return base / f"pywing-{digest}.lock", str(base / f"pywing-{digest}.sock")

    def acquire(self, app_id: str, on_second_instance: SecondInstanceCallback) -> bool:
        from multiprocessing.connection import Listener

        lock_path, socket_path = self._paths(app_id)
        lock_file = open(lock_path, "a+")
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_file.close()
            self._forward(socket_path)
            return False
        self._lock_file = lock_file
        try:
            os.unlink(socket_path)
        except FileNotFoundError:
            pass
        try:
            self._listener = Listener(socket_path, family="AF_UNIX")
        except Exception:
            self.release()
            raise
        self._socket_path = socket_path
        thread = threading.Thread(
            target=self._serve,
            args=(self._listener, on_second_instance),
            name="pywing-single-instance",
            daemon=True,
        )
        thread.start()
        return True

    def _forward(self, socket_path: str) -> None:
        from multiprocessing.connection import Client

        payload = json.dumps({"args": sys.argv[1:], "cwd": os.getcwd()}).encode("utf-8")
        deadline = time.time() + 2.0
        last_error: Exception | None = None
        while time.time() < deadline:
            try:
                with Client(socket_path, family="AF_UNIX") as conn:
                    conn.send_bytes(payload)
                return
            except Exception as exc:  # noqa: BLE001 — primary may still be starting
                last_error = exc
                time.sleep(0.05)
        logger.warning("could not contact the running instance: %s", last_error)

    def _serve(self, listener: Any, callback: SecondInstanceCallback) -> None:
        while True:
            try:
                conn = listener.accept()
            except Exception:  # noqa: BLE001 — listener closed on release
                return
            try:
                raw = conn.recv_bytes()
                payload = json.loads(raw.decode("utf-8"))
                if isinstance(payload, dict):
                    callback(payload)
            except Exception:  # noqa: BLE001
                logger.exception("single-instance message failed")
            finally:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass

    def release(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.close()
            except Exception:  # noqa: BLE001
                pass
        socket_path = self._socket_path
        self._socket_path = None
        if socket_path:
            try:
                os.unlink(socket_path)
            except FileNotFoundError:
                pass
            except Exception:  # noqa: BLE001
                pass
        lock_file = self._lock_file
        self._lock_file = None
        if lock_file is not None:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            except Exception:  # noqa: BLE001
                pass
            try:
                lock_file.close()
            except Exception:  # noqa: BLE001
                pass


def create_linux_services(
    *,
    call_on_main: Callable[[Callable[[], Any]], Any],
    resolve_window: Callable[[Any], Any],
) -> PlatformServices:
    return PlatformServices(
        dialogs=LinuxDialogService(call_on_main, resolve_window),
        clipboard=LinuxClipboardService(call_on_main),
        notifications=LinuxNotificationService(call_on_main),
        single_instance=LinuxSingleInstanceService(),
        global_shortcut=LinuxGlobalShortcutService(),
    )
