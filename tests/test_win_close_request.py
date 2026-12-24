from __future__ import annotations

import sys
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_win32_controller_close_and_interception_payloads() -> None:
    from pywing.platforms.win.window_controller import Win32WindowController

    controller = Win32WindowController()
    controller._call = MagicMock()

    controller.close()
    controller._call.assert_called_with("close", window=None, force=False)
    controller.close(window="second", force=True)
    controller._call.assert_called_with("close", window="second", force=True)

    controller.set_close_interception(True, window=123)
    controller._call.assert_called_with(
        "set_close_interception", enabled=True, window=123
    )
    controller.resolve_close("req-1", False, window=123)
    controller._call.assert_called_with(
        "resolve_close", request_id="req-1", allow=False, window=123
    )
