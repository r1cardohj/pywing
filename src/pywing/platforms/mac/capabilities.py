"""macOS implementations of the platform capability services."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pywing.platforms.capabilities import (
    PlatformServices,
    SecondInstanceCallback,
)
from pywing.platforms.mac.shortcuts import MacGlobalShortcutService

logger = logging.getLogger("pywing.mac.capabilities")

_TEXT_TYPE = "public.utf8-plain-text"


def _extensions(filters: list[dict[str, Any]] | None) -> list[str]:
    if not filters:
        return []
    result: list[str] = []
    for item in filters:
        for ext in item.get("extensions", []) or []:
            clean = str(ext).strip().lstrip("*.")
            if clean and clean not in result:
                result.append(clean)
    return result


def _initial_url(default_path: str | None):
    if not default_path:
        return None
    from Foundation import NSURL

    if os.path.isdir(default_path):
        return NSURL.fileURLWithPath_(default_path)
    parent = os.path.dirname(default_path)
    if parent and os.path.isdir(parent):
        return NSURL.fileURLWithPath_(parent)
    return None


class MacDialogService:
    def __init__(
        self,
        call_on_main: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], Any],
    ) -> None:
        self._call_on_main = call_on_main
        self._resolve_window = resolve_window

    def _run_panel(self, panel: Any, default_path: str | None, filters: Any) -> int:
        url = _initial_url(default_path)
        if url is not None:
            panel.setDirectoryURL_(url)
        extensions = _extensions(filters)
        if extensions:
            try:
                panel.setAllowedFileTypes_(extensions)
            except Exception:  # noqa: BLE001 — deprecated but still supported
                logger.debug("setAllowedFileTypes failed", exc_info=True)
        try:
            panel.setNameFieldStringValue_(os.path.basename(default_path or ""))
        except Exception:  # noqa: BLE001 — only NSSavePanel has this
            pass
        return int(panel.runModal())

    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            from AppKit import NSOpenPanel

            self._resolve_window(window)
            panel = NSOpenPanel.openPanel()
            if title:
                panel.setTitle_(title)
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(False)
            panel.setAllowsMultipleSelection_(False)
            if self._run_panel(panel, default_path, filters) != 1:
                return None
            url = panel.URL()
            return str(url.path()) if url is not None else None

        return self._call_on_main(run)

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        def run() -> list[str]:
            from AppKit import NSOpenPanel

            self._resolve_window(window)
            panel = NSOpenPanel.openPanel()
            if title:
                panel.setTitle_(title)
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(False)
            panel.setAllowsMultipleSelection_(True)
            if self._run_panel(panel, default_path, filters) != 1:
                return []
            return [str(url.path()) for url in (panel.URLs() or [])]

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
            from AppKit import NSSavePanel

            self._resolve_window(window)
            panel = NSSavePanel.savePanel()
            if title:
                panel.setTitle_(title)
            if self._run_panel(panel, default_path, filters) != 1:
                return None
            url = panel.URL()
            return str(url.path()) if url is not None else None

        return self._call_on_main(run)

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        def run() -> str | None:
            from AppKit import NSOpenPanel

            self._resolve_window(window)
            panel = NSOpenPanel.openPanel()
            if title:
                panel.setTitle_(title)
            panel.setCanChooseFiles_(False)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(False)
            panel.setCanCreateDirectories_(True)
            if self._run_panel(panel, default_path, None) != 1:
                return None
            url = panel.URL()
            return str(url.path()) if url is not None else None

        return self._call_on_main(run)


class MacClipboardService:
    def read_text(self) -> str:
        from AppKit import NSPasteboard

        value = NSPasteboard.generalPasteboard().stringForType_(_TEXT_TYPE)
        return str(value or "")

    def write_text(self, text: str) -> None:
        from AppKit import NSPasteboard

        pasteboard = NSPasteboard.generalPasteboard()
        pasteboard.clearContents()
        pasteboard.setString_forType_(text, _TEXT_TYPE)


class MacNotificationService:
    def send(self, title: str, body: str = "") -> None:
        try:
            try:
                from AppKit import NSUserNotification, NSUserNotificationCenter
            except ImportError:
                from Foundation import (  # type: ignore[attr-defined]
                    NSUserNotification,
                    NSUserNotificationCenter,
                )

            notification = NSUserNotification.alloc().init()
            notification.setTitle_(title or "")
            notification.setInformativeText_(body or "")
            NSUserNotificationCenter.defaultUserNotificationCenter().deliverNotification_(
                notification
            )
        except Exception:  # noqa: BLE001 — notification support is optional
            logger.warning("macOS notification could not be delivered", exc_info=True)


class MacSingleInstanceService:
    """POSIX lock file + Unix socket single-instance channel."""

    def __init__(self) -> None:
        self._lock_file: Any = None
        self._listener: Any = None
        self._socket_path: str | None = None

    @staticmethod
    def _paths(app_id: str) -> tuple[Path, str]:
        digest = hashlib.sha1(app_id.encode("utf-8")).hexdigest()[:16]
        base = Path("/tmp") if Path("/tmp").is_dir() else Path(tempfile.gettempdir())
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


def create_mac_services(
    *,
    call_on_main: Callable[[Callable[[], Any]], Any],
    resolve_window: Callable[[Any], Any],
) -> PlatformServices:
    return PlatformServices(
        dialogs=MacDialogService(call_on_main, resolve_window),
        clipboard=MacClipboardService(),
        notifications=MacNotificationService(),
        single_instance=MacSingleInstanceService(),
        global_shortcut=MacGlobalShortcutService(call_on_main),
    )
