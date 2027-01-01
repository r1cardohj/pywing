"""Real-window E2E for async UI callbacks, thread-marshalled Signal and Timer."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pywing.testing import launch


def _find_host_exe() -> Path | None:
    if sys.platform not in ("win32", "darwin"):
        return None
    from pywing.host.launcher import host_exe_path

    exe = host_exe_path()
    return exe if exe.is_file() else None


_HOST_EXE = _find_host_exe()

pytestmark = pytest.mark.skipif(
    _HOST_EXE is None,
    reason="native pywing_host binary is available only on Windows and macOS",
)


def _write_project(tmp_path: Path) -> Path:
    project = tmp_path / "async-dispatch"
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        '[app]\nname = "async-dispatch"\nentry = "src-pywing/main.py"\n'
        'title = "Async Dispatch"\nui = "native"\n',
        encoding="utf-8",
    )
    source = '''
import threading

from pywing import App, Button, Column, NativeView, Signal, Text, get_window
from pywing.ui import Timer, run_on_ui

async_status = Signal("async idle")
burst_status = Signal("burst idle")
timer_ticks = Signal(0)
thread_safety = Signal("threads pending")

ui_thread_id = None
timer_ref = None


def on_timer_tick():
    global timer_ref
    timer_ticks.update(lambda n: n + 1)
    if timer_ticks.value >= 3 and timer_ref is not None:
        timer_ref.stop()


async def async_click_handler():
    import asyncio
    await asyncio.sleep(0.15)
    async_status.set("async done")


def start_burst():
    def worker():
        for i in range(30):
            burst_status.set(f"burst {i}")
        burst_status.set("burst final")
    threading.Thread(target=worker, daemon=True).start()


def start_timer():
    global timer_ref
    if timer_ref is None:
        timer_ref = Timer(0.1, on_timer_tick, repeat=True, post=run_on_ui)
        timer_ref.start()


def record_thread(_value):
    if ui_thread_id is not None:
        thread_safety.set(
            "threads ok" if threading.get_ident() == ui_thread_id else "wrong thread"
        )


async_status._subscribe(record_thread)
burst_status._subscribe(record_thread)


def build():
    global ui_thread_id
    ui_thread_id = threading.get_ident()
    return Column(
        Text(async_status.map(lambda v: f"status={v}")),
        Button("Async Work", on_click=async_click_handler, width=220, height=36),
        Text(burst_status.map(lambda v: f"burst={v}")),
        Button("Burst", on_click=start_burst, width=220, height=36),
        Text(timer_ticks.map(lambda n: f"timer-ticks={n}")),
        Button("Start Timer", on_click=start_timer, width=220, height=36),
        Text(thread_safety.map(lambda v: f"safety={v}")),
        Button("Close App", on_click=lambda: app.call_later(0.4, get_window().quit), width=220, height=36),
        padding=20, gap=10, width="fill", height="fill",
    )


app = App(
    title="Async Dispatch E2E",
    width=480, height=480,
    splash=False,
    content=NativeView(build),
)
app.run()
'''
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


def test_async_dispatch_and_timer_end_to_end(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="async-dispatch",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        app.wait_for("status=", text="status=async idle", timeout=15.0)

        app.click("Async Work")
        app.wait_for("status=", text="status=async done", timeout=5.0)

        app.click("Burst")
        app.wait_for("burst=", text="burst=burst final", timeout=5.0)
        app.wait_for("safety=", text="safety=threads ok", timeout=5.0)

        app.click("Start Timer")
        app.wait_for("timer-ticks=", text="timer-ticks=3", timeout=5.0)
        app.wait_for("safety=", text="safety=threads ok", timeout=5.0)

        app.click("Close App")
        assert app.process.wait(timeout=10) == 0
