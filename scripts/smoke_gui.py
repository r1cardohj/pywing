"""GUI smoke against the real App host (pywin32 + WebView2 Core)."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / ".smoke-ui.html"
HTML.write_text(
    """<!doctype html>
<html><body>
<script>
async function run() {
  const wait = () => new Promise((resolve, reject) => {
    if (window.pauri) return resolve();
    const t = setTimeout(() => reject(new Error("bridge timeout")), 8000);
    window.addEventListener("pauri-ready", () => { clearTimeout(t); resolve(); }, { once: true });
  });
  try {
    await wait();
    const msg = await pauri._smoke_echo({ value: "gui" });
    await pauri._smoke_finish({ msg });
  } catch (e) {
    await pauri._smoke_finish({ error: String(e && e.message ? e.message : e) });
  }
}
run();
</script>
</body></html>
""",
    encoding="utf-8",
)

from pauri import App, command  # noqa: E402

RESULT: dict[str, object] = {"ok": False, "error": "timeout"}


@command(name="_smoke_echo")
def _smoke_echo(value: str = "ok") -> str:
    return f"echo:{value}"


@command(name="_smoke_finish")
def _smoke_finish(msg: str | None = None, error: str | None = None) -> str:
    import win32con
    import win32gui

    if error:
        RESULT.clear()
        RESULT.update({"ok": False, "error": error})
    else:
        RESULT.clear()
        RESULT.update({"ok": True, "value": msg})

    # Close any top-level window created by this process class prefix.
    def _enum(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title == "pauri smoke":
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return True

    win32gui.EnumWindows(_enum, None)
    return "ok"


def main() -> int:
    def watchdog() -> None:
        time.sleep(30)
        if not RESULT.get("ok"):
            try:
                _smoke_finish(error="watchdog timeout")
            except Exception:
                pass

    threading.Thread(target=watchdog, daemon=True).start()

    app = App(
        title="pauri smoke",
        width=640,
        height=400,
        url=str(HTML),
        base_dir=ROOT,
        debug=True,
    )
    app.run()
    print(json.dumps(RESULT))
    return 0 if RESULT.get("ok") and RESULT.get("value") == "echo:gui" else 1


if __name__ == "__main__":
    raise SystemExit(main())
