from __future__ import annotations

from pathlib import Path

import pytest

from pywing.project import DEFAULT_TOML

INDEX_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8" /><title>pywing E2E host app</title></head>
<body>
  <h1>Host E2E</h1>
  <input id="val" value="initial" />
  <button id="ping">Ping</button>
  <p id="out">not pinged</p>

  <button id="open-child">Open child</button>
  <p id="child-id"></p>

  <button id="run-events">Run events</button>
  <button id="unlisten-late">Unlisten and late</button>
  <p id="unlisten-done"></p>

  <script>
    window.__ticks = [];
    window.__early = [];
    let unlistenTick = null;

    function setupListeners() {
      if (window.pywing && !unlistenTick) {
        unlistenTick = pywing.listen("tick", (e) => window.__ticks.push(e.payload));
        pywing.listen("early-progress", (e) => window.__early.push(e.payload.seq));
      }
    }
    setupListeners();
    window.addEventListener("pywing-ready", setupListeners, { once: true });

    document.getElementById("ping").addEventListener("click", async () => {
      const value = document.getElementById("val").value;
      const res = await pywing.invoke("echo", { value });
      document.getElementById("out").textContent = res;
    });

    document.getElementById("open-child").addEventListener("click", async () => {
      const id = await pywing.invoke("open_child", {});
      document.getElementById("child-id").textContent = String(id);
    });

    document.getElementById("run-events").addEventListener("click", async () => {
      await pywing.invoke("emit_ticks", {});
    });

    document.getElementById("unlisten-late").addEventListener("click", async () => {
      if (unlistenTick) unlistenTick();
      await pywing.invoke("emit_late", {});
      document.getElementById("unlisten-done").textContent = "done";
    });
  </script>
</body>
</html>
"""

MAIN_PY = '''from __future__ import annotations

import asyncio
import sys
import threading
import time
from pathlib import Path

from pywing import App, command, emit, get_window
from pywing.events import EMITTER
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve().parent)


@command
def echo(value: str = "") -> str:
    return f"echo:{value}"


@command
def open_child() -> int:
    return int(get_window().open(label="child", title="Host E2E Child", width=480, height=320))


@command
async def emit_ticks() -> str:
    for i in range(3):
        emit("tick", {"i": i, "src": "async"})
        await asyncio.sleep(0.03)

    def worker_emit() -> None:
        emit("tick", {"i": 3, "src": "thread"})

    worker = threading.Thread(target=worker_emit)
    worker.start()
    worker.join()
    return "sent"


@command
def emit_late() -> str:
    emit("tick", {"i": 99, "src": "late"})
    return "ok"


if __name__ == "__main__":
    stop = threading.Event()

    def emit_early() -> None:
        deadline = time.time() + 8
        while not EMITTER.is_bound and time.time() < deadline and not stop.is_set():
            time.sleep(0.01)
        time.sleep(0.15)
        for seq in range(5):
            if stop.is_set():
                return
            emit("early-progress", {"seq": seq})
            time.sleep(0.04)

    t = threading.Thread(target=emit_early, daemon=True)
    t.start()
    try:
        App(base_dir=ROOT, debug=False, splash=False).run()
    finally:
        stop.set()
'''


@pytest.fixture
def host_app(tmp_path: Path) -> Path:
    app_dir = tmp_path / "host-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "dist-frontend").mkdir()
    (app_dir / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="host-e2e", title="Host E2E"), encoding="utf-8"
    )
    (app_dir / "src-pywing" / "main.py").write_text(MAIN_PY, encoding="utf-8")
    (app_dir / "dist-frontend" / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    return app_dir
