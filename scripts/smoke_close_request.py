"""Windows GUI smoke for cancelable close requests and forced close.

Verifies on real WebView2 windows that:
1. ``close-requested`` + ``preventDefault()`` keeps a WM_CLOSE window open, and
   cancelling once does not wedge subsequent close requests.
2. ``window.close({ force: true })`` bypasses a preventing listener and closes
   only the target window.
3. An unprevented ``close-requested`` closes the last window and exits cleanly.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import win32con
import win32gui

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pywing import App, command, emit, get_window  # noqa: E402

PRIMARY_TITLE = "pywing close request smoke"
CHILD_TITLE = "pywing close request force child"

RESULT: dict[str, Any] = {
    "passed": False,
    "error": "timeout",
    "close_events": [],
}
_READY_LABELS: set[str] = set()
_MODE_ACKS: dict[str, str] = {}
_CLOSE_EVENTS: list[dict[str, Any]] = []


@command(name="_smoke_close_ready")
def _ready(label: str = "") -> str:
    _READY_LABELS.add(label)
    return "ok"


@command(name="_smoke_close_mode_ack")
def _mode_ack(label: str = "", mode: str = "") -> str:
    _MODE_ACKS[label] = mode
    return "ok"


@command(name="_smoke_close_event")
def _close_event(
    label: str = "",
    count: int = 0,
    prevented: bool = False,
    window_id: int = 0,
) -> str:
    _CLOSE_EVENTS.append(
        {
            "label": label,
            "count": count,
            "prevented": prevented,
            "window_id": window_id,
        }
    )
    RESULT["close_events"] = list(_CLOSE_EVENTS)
    return "ok"


def _find_hwnd(title: str) -> int | None:
    found: list[int] = []

    def cb(hwnd: int, _lparam) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == title:
            found.append(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    return found[0] if found else None


def _wait_for(predicate, description: str, timeout: float = 10.0) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {description}; result={RESULT}")


def main() -> int:
    html = """<!doctype html>
<html><body style="margin:0;font:16px sans-serif;background:#fff;color:#222">
<h1 style="margin:20px">pywing close-request smoke</h1>
<script>
let label = "";
let mode = "prevent";
let closeCount = 0;
async function start() {
  for (let i = 0; i < 200 && !window.pywing; i++) {
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  const py = window.pywing;
  if (!py) return;
  label = await py.window.getLabel();
  py.listen("smoke-mode", (event) => {
    mode = event.payload.mode;
    py._smoke_close_mode_ack({ label, mode }).catch(() => {});
  });
  py.listen("close-requested", (event) => {
    closeCount += 1;
    const count = closeCount;
    if (mode === "allow") return;
    event.preventDefault();
    py._smoke_close_event({
      label, count, prevented: true, window_id: event.payload.windowId
    }).catch(() => {});
    if (mode === "force") {
      setTimeout(() => {
        py.window.close({ force: true }).catch(() => {});
      }, 50);
    }
  });
  await py._smoke_close_ready({ label });
}
start().catch(() => {});
</script></body></html>"""

    def controller(hwnd_box: dict[str, int]) -> None:
        try:
            _wait_for(
                lambda: "main" in _READY_LABELS and PRIMARY_TITLE in titles_seen(),
                "primary webview close listener ready",
                timeout=20.0,
            )
            primary = _find_hwnd(PRIMARY_TITLE)
            assert primary is not None
            hwnd_box["primary"] = primary

            win32gui.PostMessage(primary, win32con.WM_CLOSE, 0, 0)
            _wait_for(
                lambda: len([e for e in _CLOSE_EVENTS if e["label"] == "main"]) >= 1,
                "first close-requested event",
            )
            time.sleep(0.3)
            assert win32gui.IsWindow(primary), "first cancelled close destroyed window"

            win32gui.PostMessage(primary, win32con.WM_CLOSE, 0, 0)
            _wait_for(
                lambda: len([e for e in _CLOSE_EVENTS if e["label"] == "main"]) >= 2,
                "second close-requested event after cancel",
            )
            main_events = [e for e in _CLOSE_EVENTS if e["label"] == "main"]
            assert [e["count"] for e in main_events[:2]] == [1, 2], main_events
            assert all(e["prevented"] for e in main_events[:2]), main_events
            assert all(e["window_id"] == primary for e in main_events[:2]), main_events
            time.sleep(0.3)
            assert win32gui.IsWindow(primary), "second cancelled close destroyed window"

            child = int(
                get_window().open(
                    label="force-child",
                    title=CHILD_TITLE,
                    width=420,
                    height=280,
                )
            )
            _wait_for(
                lambda: "force-child" in _READY_LABELS and win32gui.IsWindow(child),
                "secondary force-child window ready",
                timeout=20.0,
            )
            emit("smoke-mode", {"mode": "force"}, window=child)
            _wait_for(
                lambda: _MODE_ACKS.get("force-child") == "force",
                "force mode ack on child",
            )
            win32gui.PostMessage(child, win32con.WM_CLOSE, 0, 0)
            _wait_for(
                lambda: not win32gui.IsWindow(child),
                "force close to destroy child window",
            )
            time.sleep(0.3)
            assert win32gui.IsWindow(primary), "closing child destroyed primary window"
            child_events = [e for e in _CLOSE_EVENTS if e["label"] == "force-child"]
            assert len(child_events) == 1, child_events
            assert child_events[0]["window_id"] == child, child_events

            emit("smoke-mode", {"mode": "allow"}, window=primary)
            _wait_for(
                lambda: _MODE_ACKS.get("main") == "allow",
                "allow mode ack on primary",
            )
            win32gui.PostMessage(primary, win32con.WM_CLOSE, 0, 0)
            _wait_for(
                lambda: not win32gui.IsWindow(primary),
                "unprevented close-requested to destroy primary window",
            )
            RESULT["passed"] = True
            RESULT["error"] = None
        except BaseException as exc:  # noqa: BLE001
            RESULT["error"] = repr(exc)
            try:
                get_window().quit()
            except Exception:  # noqa: BLE001
                pass

    def titles_seen() -> set[str]:
        titles: set[str] = set()

        def cb(hwnd: int, _lparam) -> bool:
            if win32gui.IsWindowVisible(hwnd):
                titles.add(win32gui.GetWindowText(hwnd))
            return True

        win32gui.EnumWindows(cb, None)
        return titles

    with tempfile.TemporaryDirectory(prefix="pywing-close-smoke-") as tmp:
        frontend = Path(tmp)
        (frontend / "index.html").write_text(html, encoding="utf-8")
        app = App(
            title=PRIMARY_TITLE,
            width=640,
            height=420,
            url="pywing://localhost/",
            base_dir=frontend,
            splash=False,
        )
        app.frontend_dist = frontend

        hwnd_box: dict[str, int] = {}
        thread = threading.Thread(target=controller, args=(hwnd_box,))
        thread.start()
        watchdog = threading.Timer(40.0, lambda: get_window().quit())
        watchdog.daemon = True
        watchdog.start()
        try:
            app.run()
        finally:
            watchdog.cancel()
            thread.join(timeout=5.0)

    print(json.dumps(RESULT))
    return 0 if RESULT.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
