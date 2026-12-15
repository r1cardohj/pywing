"""Demo app backend; plugins are registered in pywing.toml."""

from __future__ import annotations

from pathlib import Path

from pywing import App, SplashOptions
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


if __name__ == "__main__":
    app = App(
        title="pywing plugin demo",
        width=760,
        height=620,
        url="pywing://localhost/",
        base_dir=ROOT,
        background="#0f1419",
        splash=SplashOptions(subtitle="Loading plugins…"),
    )
    app.run()
