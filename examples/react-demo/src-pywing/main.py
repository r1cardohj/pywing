"""React example backend; the greeter plugin is registered in pywing.toml."""

from __future__ import annotations

from pathlib import Path

from pywing import App, SplashOptions
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


if __name__ == "__main__":
    app = App(
        title="pywing react demo",
        width=820,
        height=640,
        url="pywing://localhost/",
        base_dir=ROOT,
        background="#0f1419",
        splash=SplashOptions(subtitle="Loading React app…"),
    )
    app.run()
