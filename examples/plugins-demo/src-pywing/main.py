"""Interactive demo of the built-in plugins (dialogs, clipboard, notifications, single instance)."""

from __future__ import annotations

from pathlib import Path

from pywing import App, SplashOptions
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


if __name__ == "__main__":
    app = App(
        title="pywing plugins demo",
        width=860,
        height=680,
        url="pywing://localhost/",
        base_dir=ROOT,
        background="#0f1419",
        splash=SplashOptions(subtitle="Loading plugins…"),
        # Plugins are registered in pywing.toml under [plugins].
    )
    app.run()
