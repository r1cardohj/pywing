"""Instrumented minimal app for startup / memory benchmarks.

Set PAURI_BENCH_OUT to a JSON path: the app writes timing marks when the
frontend bridge is ready, then idles until <out>.quit appears (30s max).
All marks are relative to T_ENTRY; the launcher aligns them via wall_entry.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

T_ENTRY = time.perf_counter()
WALL_ENTRY = time.time()

from pauri import App, command, get_window  # noqa: E402
from pauri.project import resolve_app_root  # noqa: E402

T_IMPORTS = time.perf_counter()

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)
OUT = os.environ.get("PAURI_BENCH_OUT")
APP_RUN_MS = 0.0


def _watch_for_quit() -> None:
    import threading

    quit_file = Path(f"{OUT}.quit")

    def _watch() -> None:
        deadline = time.time() + 30
        while time.time() < deadline:
            if quit_file.exists():
                break
            time.sleep(0.1)
        get_window().quit()

    threading.Thread(target=_watch, daemon=True).start()


@command(name="_bench_ready")
def _bench_ready(dom_ms: float = 0.0) -> str:
    ready = time.perf_counter()
    payload = {
        "wall_entry": WALL_ENTRY,
        "pid": os.getpid(),
        "imports_ms": (T_IMPORTS - T_ENTRY) * 1000,
        "app_run_ms": APP_RUN_MS,
        "bridge_ready_ms": (ready - T_ENTRY) * 1000,
        "frontend_dom_ms": dom_ms,
    }
    if OUT:
        Path(OUT).write_text(json.dumps(payload), encoding="utf-8")
        _watch_for_quit()
    return "ok"


if __name__ == "__main__":
    APP_RUN_MS = (time.perf_counter() - T_ENTRY) * 1000
    app = App(
        title="pauri bench",
        width=800,
        height=600,
        url="pauri://localhost/",
        base_dir=ROOT,
    )
    app.run()
