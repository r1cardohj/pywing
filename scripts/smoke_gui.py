"""GUI smoke against the real native App host."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / ".smoke-gui"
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
    const msg = await pywing._smoke_echo({ value: "gui" });
    await pywing._smoke_finish({ msg });
  } catch (e) {
    await pywing._smoke_finish({ error: String(e && e.message ? e.message : e) });
  }
}
run();
</script>
</body></html>
""",
    encoding="utf-8",
)

from pywing import App, command, get_window  # noqa: E402

RESULT: dict[str, object] = {"ok": False, "error": "timeout"}


@command(name="_smoke_echo")
def _smoke_echo(value: str = "ok") -> str:
    return f"echo:{value}"


@command(name="_smoke_finish")
def _smoke_finish(msg: str | None = None, error: str | None = None) -> str:
    if error:
        RESULT.clear()
        RESULT.update({"ok": False, "error": error})
    else:
        RESULT.clear()
        RESULT.update({"ok": True, "value": msg})
    get_window().quit()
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
        title="pywing smoke",
        width=640,
        height=400,
        url="pywing://localhost/",
        base_dir=ROOT,
        debug=True,
    )
    app.frontend_dist = FRONTEND
    app.run()
    print(json.dumps(RESULT))
    return 0 if RESULT.get("ok") and RESULT.get("value") == "echo:gui" else 1


if __name__ == "__main__":
    raise SystemExit(main())
