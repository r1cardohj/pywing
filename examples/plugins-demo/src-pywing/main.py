"""Interactive demo of the built-in plugins (dialogs, clipboard, notifications, single instance)."""

from __future__ import annotations

from pathlib import Path

from pywing import App, SplashOptions
from pywing.plugins.clipboard import clipboard
from pywing.plugins.dialogs import dialogs
from pywing.plugins.notifications import notifications
from pywing.plugins.single_instance import single_instance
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
        plugins=[
            dialogs(),
            clipboard(),
            notifications(),
            single_instance("com.pywing.plugins-demo"),
        ],
    )
    app.run()
