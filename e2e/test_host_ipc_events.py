"""Real-window host smoke tests (IPC, multi-window, events) via pywing.testing.launch.

Run explicitly (outside default `pytest -q` unit suite):
    pytest e2e/ -v
On Linux without a desktop session, run under Xvfb:
    xvfb-run -a -s "-screen 0 1280x720x24" python -m pytest e2e/ -v
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from pywing.testing import launch

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="real-window E2E tests on Linux require a display (run under xvfb-run)",
)


def test_command_ipc_echo_and_webview_screenshot(host_app: Path, tmp_path: Path) -> None:
    with launch(host_app, startup_timeout=60.0) as app:
        app.fill("#val", "gui")
        app.click("#ping")
        assert app.wait_for("#out", text="echo:gui", timeout=10.0) == "echo:gui"
        assert app.eval("document.getElementById('out').textContent") == "echo:gui"

        shot = app.screenshot(tmp_path / "screenshots" / "ipc-ok.png")
        data = shot.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 500


def test_multi_window_ipc_roundtrip_and_default_url_inheritance(host_app: Path) -> None:
    with launch(host_app, startup_timeout=60.0) as app:
        app.click("#open-child")
        app.wait_until(
            "document.getElementById('child-id').textContent.trim().length > 0",
            timeout=20.0,
        )
        child_id = int(app.text("#child-id"))

        windows = app.windows()
        assert len(windows) >= 2
        child_info = next(w for w in windows if int(w["id"]) == child_id)
        assert child_info["label"] == "child"
        assert child_info["title"] == "Host E2E Child"

        # Child hwnd returns before its webview DOM finishes loading; wait for DOM.
        app.wait_for("#val", window=child_id, timeout=20.0)
        app.fill("#val", "second", window=child_id)
        app.click("#ping", window=child_id)
        assert (
            app.wait_for("#out", text="echo:second", window=child_id, timeout=15.0)
            == "echo:second"
        )
        child_url = str(app.eval("location.href", window=child_id))
        assert child_url.startswith("pywing://localhost")


def test_events_async_worker_unlisten_and_early_buffering(host_app: Path) -> None:
    with launch(host_app, startup_timeout=60.0) as app:
        app.wait_until(
            "window.__early && window.__early.length === 5", timeout=15.0
        )
        assert app.eval("window.__early") == [0, 1, 2, 3, 4]

        app.click("#run-events")
        app.wait_until("window.__ticks && window.__ticks.length >= 4", timeout=15.0)
        ticks = app.eval("window.__ticks")
        assert [t["i"] for t in ticks] == [0, 1, 2, 3]
        assert [t["src"] for t in ticks[:3]] == ["async"] * 3
        assert ticks[-1]["src"] == "thread"

        # After unlisten(), an event emitted by emit_late must never reach __ticks.
        app.click("#unlisten-late")
        app.wait_for("#unlisten-done", text="done", timeout=10.0)
        time.sleep(0.25)
        assert app.eval("window.__ticks") == ticks


def test_stream_break_and_abort_signal_cancel_backend_work(host_app: Path) -> None:
    with launch(host_app, startup_timeout=60.0) as app:
        app.click("#run-stream")
        app.wait_until(
            "document.getElementById('stream-out').textContent.endsWith(']]')",
            timeout=15.0,
        )
        stream_text = app.text("#stream-out")
        assert stream_text.startswith("[[0,") and stream_text.endswith("]]"), stream_text
        app.wait_until("window.__streamClosed === 1", timeout=10.0)
        time.sleep(0.2)
        assert app.text("#stream-out") == stream_text

        app.click("#cancel-command")
        cancel_out = app.wait_for("#cancel-out", text="AbortError", timeout=10.0)
        assert cancel_out == "AbortError"
        app.wait_until("window.__commandCancelled === 1", timeout=10.0)
