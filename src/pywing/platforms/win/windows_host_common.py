# ruff: noqa: F401
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

import win32con

from pywing.platforms.win.native import Native

logger = logging.getLogger("pywing.win")

WM_WEBVIEW_READY = win32con.WM_APP + 1

WM_TRAYICON = win32con.WM_APP + 20

SPLASH_TIMER_ID = 0x50

BACKGROUND_TIMER_ID = 0x51

NATIVE_FRAME_TIMER_ID = 0x52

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

def _create_webview_environment(native: Native, user_data: Path) -> None:
    """Shared WebView2 environment, with the pywing:// custom scheme."""
    from pywing.protocol import PYWING_ORIGIN, PYWING_SCHEME

    native.create_environment(user_data, PYWING_SCHEME, [PYWING_ORIGIN])
