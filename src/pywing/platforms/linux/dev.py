"""Local reload channel between ``pywing dev`` and the Linux app process."""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

from pywing.devprotocol import reload_socket_path

logger = logging.getLogger("pywing.linux.dev")


class ReloadServer:
    """A tiny Unix-domain socket server; callbacks are scheduled by the host."""

    def __init__(self, root: Path, on_reload: Callable[[], None]) -> None:
        self.path = reload_socket_path(root)
        self.on_reload = on_reload
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()

    def start(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.unlink(missing_ok=True)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            server.bind(str(self.path))
            server.listen()
            server.settimeout(0.2)
        except BaseException:
            server.close()
            raise
        self._socket = server
        self._thread = threading.Thread(
            target=self._serve, name="pywing-linux-reload", daemon=True
        )
        self._thread.start()

    def _serve(self) -> None:
        server = self._socket
        if server is None:
            return
        while not self._stopping.is_set():
            try:
                connection, _ = server.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with connection:
                try:
                    request = connection.recv(64)
                except OSError:
                    continue
            if request.strip() == b"reload":
                try:
                    self.on_reload()
                except Exception:  # noqa: BLE001 — dev reload must not kill the app
                    logger.exception("failed to schedule UI reload")

    def close(self) -> None:
        self._stopping.set()
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        self.path.unlink(missing_ok=True)


def request_ui_reload(root: Path, *, retries: int = 40, delay_s: float = 0.05) -> bool:
    """Send a reload request to the running app. Return ``True`` if accepted."""
    path = reload_socket_path(root)
    for attempt in range(retries):
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(0.25)
        try:
            client.connect(str(path))
            client.sendall(b"reload\n")
            return True
        except OSError:
            if attempt + 1 < retries:
                time.sleep(delay_s)
        finally:
            client.close()
    return False
