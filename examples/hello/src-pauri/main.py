"""Minimal pauri demo backend (src-pauri)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from pauri import (
    App,
    Menu,
    MenuItem,
    SplashOptions,
    TrayOptions,
    command,
    emit,
    frontend_url,
    get_window,
)
from pauri.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}! (from Python)"


@command
def add(a: int, b: int) -> int:
    return int(a) + int(b)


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
    get_window().open(title="pauri about", width=420, height=320)


if __name__ == "__main__":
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
        title="pauri hello",
        width=720,
        height=480,
        url=frontend_url(),
        base_dir=ROOT,
        debug=os.environ.get("PAURI_DEV") == "1",
        background="#eef3ef",
        # Vite copies public/ into dist-frontend, so the GIF is bundled too.
        splash=SplashOptions(
            subtitle="Starting pauri…",
            animation=ROOT / "dist-frontend" / "splash.gif",
            animation_fps=12,
        ),
        close_to_tray=True,
        tray=TrayOptions(
            tooltip="pauri hello",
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
        ),
        menu=Menu(
            (
                MenuItem("window", "Window", submenu=window_menu),
                MenuItem("app", "App", submenu=app_menu),
            )
        ),
    )
    app.run()
