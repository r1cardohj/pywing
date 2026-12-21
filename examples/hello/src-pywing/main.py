"""Minimal pywing demo backend (src-pywing)."""

from __future__ import annotations

import time

T_ENTRY = time.perf_counter()
WALL_ENTRY = time.time()

import asyncio  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
from pathlib import Path  # noqa: E402

from pywing import (  # noqa: E402
    App,
    Menu,
    MenuItem,
    SplashOptions,
    TrayOptions,
    command,
    emit,
    get_window,
)
from pywing.project import resolve_app_root  # noqa: E402

T_IMPORTS = time.perf_counter()
HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)
BENCHMARK_OUT = os.environ.get("PYWING_BENCH_OUT")
APP_RUN_MS = 0.0
READY_PAYLOAD: dict = {}


@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}! (from Python)"


@command
def add(a: int, b: int) -> int:
    return int(a) + int(b)


if BENCHMARK_OUT:

    @command(name="_bench_ready")
    def _bench_ready(dom_ms: float = 0.0) -> dict:
        ready = time.perf_counter()
        READY_PAYLOAD.update(
            {
                "wall_entry": WALL_ENTRY,
                "pid": os.getpid(),
                "python_version": platform.python_version(),
                "imports_ms": (T_IMPORTS - T_ENTRY) * 1000,
                "app_run_ms": APP_RUN_MS,
                "bridge_ready_ms": (ready - T_ENTRY) * 1000,
                "frontend_dom_ms": dom_ms,
            }
        )
        return {
            "ipc_rounds": int(os.environ.get("PYWING_BENCH_IPC_ROUNDS", "100")),
            "ipc_warmup": int(os.environ.get("PYWING_BENCH_IPC_WARMUP", "5")),
        }

    @command(name="_bench_complete")
    def _bench_complete(
        ipc_ms: list[float] | None = None, error: str = ""
    ) -> str:
        output = Path(BENCHMARK_OUT)
        temporary = output.with_name(f"{output.name}.tmp")
        temporary.write_text(
            json.dumps(
                {**READY_PAYLOAD, "ipc_ms": ipc_ms or [], "error": error}
            ),
            encoding="utf-8",
        )
        os.replace(temporary, output)

        def _watch_for_quit() -> None:
            import threading

            quit_file = Path(f"{output}.quit")

            def _watch() -> None:
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    if quit_file.exists():
                        break
                    time.sleep(0.1)
                get_window().quit()

            threading.Thread(target=_watch, daemon=True).start()

        _watch_for_quit()
        return "ok"


@command
async def slow_greet(name: str = "world", delay_ms: int = 400) -> str:
    await asyncio.sleep(max(0, int(delay_ms)) / 1000.0)
    return f"Hello, {name}! (async, {delay_ms}ms)"


@command
async def stream_greet(name: str = "world", steps: int = 5) -> str:
    """Push progress events while the command is still running."""
    steps = max(1, int(steps))
    for i in range(1, steps + 1):
        await asyncio.sleep(0.25)
        emit("greet-progress", {"step": i, "total": steps, "name": name})
    return f"Hello, {name}! (streamed {steps} events)"


def open_about() -> None:
    get_window().open(title="pywing about", width=420, height=320)


if __name__ == "__main__":
    APP_RUN_MS = (time.perf_counter() - T_ENTRY) * 1000
    splash_asset = ROOT / "dist-frontend" / "splash.gif"
    if not splash_asset.is_file():
        splash_asset = ROOT / "public" / "splash.gif"

    window_menu = Menu(
        (
            MenuItem("show", "Show", action="show"),
            MenuItem("hide", "Hide to tray", action="hide"),
            None,
            MenuItem("about", "New window", action=open_about),
        )
    )
    app_menu = Menu(
        (
            MenuItem("quit", "Quit", action="quit"),
        )
    )

    app = App(
        base_dir=ROOT,
        debug=os.environ.get("PYWING_DEV") == "1",
        background="#eef3ef",
        # Vite copies public/ into dist-frontend for packaged builds; in
        # `pywing dev` there is no build yet, so fall back to public/ directly.
        splash=(
            None
            if os.environ.get("PYWING_BENCH_PLAIN_UI") == "1"
            else SplashOptions(
                subtitle="Starting pywing…",
                animation=splash_asset,
                animation_fps=12,
            )
        ),
        close_to_tray=os.environ.get("PYWING_BENCH_PLAIN_UI") != "1",
        tray=(
            None
            if os.environ.get("PYWING_BENCH_PLAIN_UI") == "1"
            else TrayOptions(
                tooltip="pywing hello",
                menu=Menu(
                    (
                        MenuItem(
                            "window",
                            "Window",
                            submenu=window_menu,
                        ),
                        None,
                        MenuItem("quit", "Quit", action="quit"),
                    )
                ),
            )
        ),
        menu=(
            None
            if os.environ.get("PYWING_BENCH_PLAIN_UI") == "1"
            else Menu(
                (
                    MenuItem("window", "Window", submenu=window_menu),
                    MenuItem("app", "App", submenu=app_menu),
                )
            )
        ),
    )
    app.run()
