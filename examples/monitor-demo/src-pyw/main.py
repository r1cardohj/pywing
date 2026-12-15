"""Interactive demo of the pyw monitor API (static frontend, no Vite)."""

from __future__ import annotations

from pathlib import Path

from pyw import App, SplashOptions
from pyw.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


if __name__ == "__main__":
    app = App(
        title="pyw monitor demo",
        width=860,
        height=780,
        url="pyw://localhost/",
        base_dir=ROOT,
        background="#0f1419",
        splash=SplashOptions(subtitle="Loading monitors…"),
    )
    app.run()
