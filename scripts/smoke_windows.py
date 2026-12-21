"""GUI smoke for multiple windows on the native backend.

The first window's IPC opens a second window; the run only passes when the
second window also finishes webview init and completes its own IPC round trip.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / ".smoke-windows"
FRONTEND.mkdir(exist_ok=True)
(FRONTEND / "index.html").write_text(
    """<!doctype html>
<html><body>
<script>
async function run() {
  const wait = () => new Promise((resolve, reject) => {
    if (window.pywing) return resolve();
    const t = setTimeout(() => reject(new Error("bridge timeout")), 8000);
    window.addEventListener("pywing-ready", () => { clearTimeout(t); resolve(); }, { once: true });
  });
  try {
    await wait();
    await pywing._smoke_echo();
  } catch (e) {
    await pywing._smoke_fail({ error: String(e && e.message ? e.message : e) });
  }
}
run();
</script>
</body></html>
""",
    encoding="utf-8",
)

from pywing import App, command, get_window  # noqa: E402

RESULT: dict[str, object] = {"ok": False, "error": "timeout", "echoes": 0}


@command(name="_smoke_echo")
def _smoke_echo() -> str:
    echoes = int(RESULT["echoes"]) + 1
    RESULT["echoes"] = echoes
    if echoes == 1:
        # Default URL is inherited from the primary window.
        get_window().open(title="pywing smoke second", width=480, height=320)
    elif echoes >= 2:
        RESULT["ok"] = True
        RESULT["error"] = None
        get_window().quit()
    return "ok"


@command(name="_smoke_fail")
def _smoke_fail(error: str = "unknown") -> str:
    RESULT["error"] = error
    get_window().quit()
    return "ok"


def main() -> int:
    def watchdog() -> None:
        time.sleep(40)
        if not RESULT.get("ok"):
            try:
                _smoke_fail("watchdog timeout")
            except Exception:
                pass

    threading.Thread(target=watchdog, daemon=True).start()

    app = App(
        title="pywing windows smoke",
        width=640,
        height=400,
        url="pywing://localhost/",
        base_dir=ROOT,
        debug=True,
    )
    app.frontend_dist = FRONTEND
    app.run()
    print(json.dumps(RESULT))
    return 0 if RESULT.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
