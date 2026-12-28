from __future__ import annotations

import logging
import sys
import threading
from typing import TYPE_CHECKING

from pywing.startup_trace import trace as _startup_trace

if TYPE_CHECKING:
    from pywing.app import App

logger = logging.getLogger("pywing.win")

_run_ui_on_current_thread = None

def _run_ui_on_current_thread(app: App) -> None:
    from pywing.platforms.win.runtime import _WindowsRuntime

    runtime = _WindowsRuntime(app)
    if runtime._initialized:
        runtime.run()

def run_windows_app(app: App) -> None:
    """Run the UI on a dedicated Python STA thread (no CLR involved)."""
    if not hasattr(sys, "coinit_flags"):
        sys.coinit_flags = 2  # COINIT_APARTMENTTHREADED, required by WebView2

    error_box: list[BaseException] = []
    done = threading.Event()

    def thread_main() -> None:
        try:
            _run_ui_on_current_thread(app)
        except BaseException as exc:  # noqa: BLE001 — surface to caller thread
            error_box.append(exc)
            logger.exception("UI thread crashed")
        finally:
            done.set()

    thread = threading.Thread(target=thread_main, name="pywing-ui")
    thread.start()
    _startup_trace("host-ui-thread-started")
    _startup_trace("host-wait-ui-thread")
    done.wait()
    thread.join()

    if error_box:
        raise RuntimeError(f"Win32 UI failed: {error_box[0]}") from error_box[0]


class WindowsHost:
    """Windows backend: Win32 windows plus the native WebView2 COM shim."""

    def __init__(self, app: App) -> None:
        self.app = app

    def run(self) -> None:
        run_windows_app(self.app)
