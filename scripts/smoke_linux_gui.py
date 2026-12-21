"""Linux GUI smoke: open a WebKitGTK window, exercise IPC, save screenshots."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else "/cursor/stores/self/media"
)
MEDIA.mkdir(parents=True, exist_ok=True)

FRONTEND = ROOT / ".smoke-linux"
FRONTEND.mkdir(exist_ok=True)
(FRONTEND / "index.html").write_text(
    """<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>pywing linux smoke</title>
  <style>
    html, body {
      margin: 0; height: 100%;
      font-family: "Segoe UI", system-ui, sans-serif;
      background: linear-gradient(160deg, #eef3ef 0%, #d7e4db 100%);
      color: #1c2b22;
    }
    main {
      min-height: 100%;
      display: grid;
      place-content: center;
      gap: 12px;
      text-align: center;
      padding: 24px;
    }
    h1 { font-size: 2rem; margin: 0; letter-spacing: -0.02em; }
    p { margin: 0; opacity: 0.85; }
    #status {
      margin-top: 8px;
      padding: 10px 14px;
      border-radius: 8px;
      background: rgba(28, 43, 34, 0.08);
      font-family: ui-monospace, monospace;
    }
  </style>
</head>
<body>
<main>
  <h1>pywing on Linux</h1>
  <p>WebKitGTK host + Python &#64;command IPC</p>
  <div id="status">waiting for bridge…</div>
</main>
<script>
async function run() {
  const status = document.getElementById("status");
  const wait = () => new Promise((resolve, reject) => {
    if (window.pywing) return resolve();
    const t = setTimeout(() => reject(new Error("bridge timeout")), 10000);
    window.addEventListener("pywing-ready", () => { clearTimeout(t); resolve(); }, { once: true });
  });
  try {
    await wait();
    status.textContent = "bridge ready — invoking greet…";
    const msg = await pywing._smoke_echo({ value: "linux" });
    status.textContent = "IPC ok: " + msg;
    await pywing._smoke_ready({ msg });
  } catch (e) {
    status.textContent = "error: " + String(e && e.message ? e.message : e);
    await pywing._smoke_ready({ error: String(e && e.message ? e.message : e) });
  }
}
run();
</script>
</body>
</html>
""",
    encoding="utf-8",
)

from pywing import App, command, get_window  # noqa: E402

RESULT: dict[str, object] = {"ok": False, "error": "timeout"}
SHOTS: list[str] = []


def _capture(tag: str) -> str | None:
    try:
        import gi

        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk

        window = get_window()
        info = window.get_info()
        # Grab the whole root window so WM chrome is included.
        display = Gdk.Display.get_default()
        if display is None:
            return None
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is None:
            return None
        geom = monitor.get_geometry()
        root = Gdk.get_default_root_window()
        pixbuf = Gdk.pixbuf_get_from_window(root, geom.x, geom.y, geom.width, geom.height)
        if pixbuf is None:
            return None
        path = MEDIA / f"linux-smoke-{tag}.png"
        pixbuf.savev(str(path), "png", [], [])
        SHOTS.append(str(path))
        print(f"[smoke] screenshot {path} (window={info.get('title')})", flush=True)
        return str(path)
    except Exception as exc:  # noqa: BLE001
        print(f"[smoke] screenshot failed: {exc}", flush=True)
        return None


@command(name="_smoke_echo")
def _smoke_echo(value: str = "ok") -> str:
    return f"echo:{value}"


@command(name="_smoke_ready")
def _smoke_ready(msg: str | None = None, error: str | None = None) -> str:
    if error:
        RESULT.clear()
        RESULT.update({"ok": False, "error": error})
    else:
        RESULT.clear()
        RESULT.update({"ok": True, "value": msg})

    def finish() -> None:
        time.sleep(0.4)
        _capture("ipc-ok" if RESULT.get("ok") else "ipc-fail")
        time.sleep(0.2)
        try:
            get_window().quit()
        except Exception:
            pass

    threading.Thread(target=finish, daemon=True).start()
    return "ok"


def main() -> int:
    def watchdog() -> None:
        time.sleep(35)
        if not RESULT.get("ok"):
            try:
                _smoke_ready(error="watchdog timeout")
            except Exception:
                pass

    def early_shot() -> None:
        # Wait until the bridge has painted content, then grab a frame
        # before the IPC-success path quits the app.
        for _ in range(40):
            time.sleep(0.1)
            if RESULT.get("ok") or RESULT.get("error") not in {None, "timeout"}:
                break
        if not SHOTS:
            _capture("window")

    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=early_shot, daemon=True).start()

    app = App(
        title="pywing linux smoke",
        width=720,
        height=480,
        url="pywing://localhost/",
        base_dir=ROOT,
        debug=True,
        splash=False,
        tray=False,
    )
    app.frontend_dist = FRONTEND
    app.run()
    print(json.dumps({"result": RESULT, "screenshots": SHOTS}))
    return 0 if RESULT.get("ok") and RESULT.get("value") == "echo:linux" else 1


if __name__ == "__main__":
    raise SystemExit(main())
