from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")


def test_host_controller_close_and_interception(monkeypatch) -> None:
    import pywing.host.window_ops as ops
    from pywing.window import WindowNotFoundError

    monkeypatch.setattr(ops, "_IsWindow", lambda hwnd: True)
    posted: list[tuple[int, int, int, int]] = []
    monkeypatch.setattr(
        ops,
        "_PostMessageW",
        lambda hwnd, msg, wp, lp: posted.append((hwnd, msg, wp, lp)) or True,
    )

    controller = ops.HostWindowController(hwnd=4242, label="main")
    controller.close()
    controller.close(window=4242, force=True)
    assert posted == [(4242, ops.WM_CLOSE, 0, 0), (4242, ops.WM_CLOSE, 0, 0)]

    with pytest.raises(WindowNotFoundError):
        controller.close(window="missing")
    assert controller.resolve_window() == 4242
    assert controller.resolve_window("main") == 4242
    controller.set_close_interception(True, window=4242)
    controller.resolve_close("req-1", True, window=4242)
