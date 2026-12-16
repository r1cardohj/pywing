"""Interactive demo of the pywing window API (static frontend, no Vite)."""

from __future__ import annotations

import time
from pathlib import Path

from pywing import App, Menu, MenuItem, SplashOptions, command, get_window
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)

_counter = {"extra": 0}


@command
def pulse_hide(delay_ms: int = 700) -> str:
    """Hide the primary window, wait, then show it again (works from any window)."""
    window = get_window()
    window.hide()
    time.sleep(max(0, int(delay_ms)) / 1000.0)
    window.show()
    return "ok"


def open_extra_window() -> None:
    """Opened from the native menu, through the Python window API."""
    _counter["extra"] += 1
    number = _counter["extra"]
    get_window().open(
        label=f"panel-{number}",
        title=f"Panel {number}",
        width=460,
        height=380,
        theme="dark",
        always_on_top=False,
    )


if __name__ == "__main__":
    window_menu = Menu(
        (
            MenuItem("new", "New window", action=open_extra_window),
        )
    )
    app_menu = Menu((MenuItem("quit", "Quit", action="quit"),))
    app = App(
        base_dir=ROOT,
        background="#eef3ef",
        splash=SplashOptions(subtitle="Loading window controls…"),
        menu=Menu(
            (
                MenuItem("window", "Window", submenu=window_menu),
                MenuItem("app", "App", submenu=app_menu),
            )
        ),
    )
    app.run()
