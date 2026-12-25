"""GUI smoke for Python -> JS events against the real native webview host.

Covers what unit tests cannot: emit() from the asyncio loop and from a plain
worker thread, delivery through the native bridge, and unlisten().
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / ".smoke-events"
FRONTEND.mkdir(exist_ok=True)
(FRONTEND / "index.html").write_text(
    """<!doctype html>
<html><body>
<script>
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function run() {
  const wait = () => new Promise((resolve, reject) => {
    if (window.pywing) return resolve();
    const t = setTimeout(() => reject(new Error("bridge timeout")), 8000);
    window.addEventListener("pywing-ready", () => { clearTimeout(t); resolve(); }, { once: true });
  });
  try {
    await wait();
    const seen = [];
    const unlisten = pywing.listen("tick", (event) => seen.push(event.payload));
    const earlySeen = [];
    pywing.listen("early-progress", (e) => earlySeen.push(e.payload.seq));

    await pywing._smoke_stream();
    await sleep(400);
    const afterStream = seen.length;

    unlisten();
    await pywing._smoke_after_unlisten();
    await sleep(300);

    await pywing._smoke_finish({ msg: JSON.stringify({ seen, afterStream, earlySeen }) });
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

from pywing import App, command, emit, get_window  # noqa: E402
from pywing.events import EMITTER  # noqa: E402

RESULT: dict[str, object] = {"ok": False, "error": "timeout"}


@command(name="_smoke_stream")
async def _smoke_stream() -> str:
    # From the asyncio loop thread.
    for i in range(3):
        emit("tick", {"i": i, "src": "async"})
        await asyncio.sleep(0.05)

    # From a plain worker thread, while the command is still running.
    worker = threading.Thread(target=lambda: emit("tick", {"i": 3, "src": "thread"}))
    worker.start()
    worker.join()
    return "sent"


@command(name="_smoke_after_unlisten")
def _smoke_after_unlisten() -> str:
    emit("tick", {"i": 99, "src": "late"})
    return "sent"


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


def _check(payload: str) -> list[str]:
    data = json.loads(payload)
    seen = data["seen"]
    problems = []
    if data["afterStream"] != 4:
        problems.append(f"expected 4 events before unlisten, got {data['afterStream']}")
    if len(seen) != 4:
        problems.append(f"unlisten() leaked events: {len(seen)} total")
    if [item["i"] for item in seen] != [0, 1, 2, 3]:
        problems.append(f"unexpected order: {seen}")
    if seen and seen[-1]["src"] != "thread":
        problems.append(f"worker-thread event missing: {seen}")
    if data.get("earlySeen") != [0, 1, 2, 3, 4]:
        problems.append(f"early pre-ready events lost or out of order: {data.get('earlySeen')}")
    return problems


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
        title="pywing events smoke",
        width=640,
        height=400,
        url="pywing://localhost/",
        base_dir=ROOT,
        debug=True,
    )
    app.frontend_dist = FRONTEND
    stop_emitter = threading.Event()

    def emit_early() -> None:
        deadline = time.time() + 8
        while not EMITTER.is_bound and time.time() < deadline and not stop_emitter.is_set():
            time.sleep(0.01)
        time.sleep(0.15)
        for seq in range(5):
            if stop_emitter.is_set():
                return
            emit("early-progress", {"seq": seq})
            time.sleep(0.04)

    early_thread = threading.Thread(target=emit_early, daemon=True)
    early_thread.start()
    try:
        app.run()
    finally:
        stop_emitter.set()

    if not RESULT.get("ok"):
        print(json.dumps(RESULT))
        return 1

    problems = _check(str(RESULT.get("value")))
    print(json.dumps({"events": json.loads(str(RESULT["value"])), "problems": problems}))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
