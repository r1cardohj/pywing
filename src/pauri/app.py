from __future__ import annotations

import logging
import sys
from pathlib import Path

from pauri.commands import CommandRegistry, get_global_registry
from pauri.ipc import IpcRouter
from pauri.menu import Menu
from pauri.tray import TrayOptions
from pauri.window import WindowOptions
from pauri.window_api import install_window_commands

logger = logging.getLogger("pauri")


class App:
    """Application entrypoint. Windows-only for the MVP."""

    def __init__(
        self,
        *,
        title: str = "pauri",
        width: int = 960,
        height: int = 640,
        url: str = "about:blank",
        debug: bool = False,
        base_dir: str | Path | None = None,
        registry: CommandRegistry | None = None,
        close_to_tray: bool = False,
        tray: TrayOptions | bool | None = None,
        menu: Menu | None = None,
    ) -> None:
        self.options = WindowOptions(
            title=title,
            width=width,
            height=height,
            url=url,
            debug=debug,
            close_to_tray=close_to_tray,
        )
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()
        self.registry = registry or get_global_registry()
        self.router = IpcRouter(self.registry)
        if tray is True:
            self.tray: TrayOptions | None = TrayOptions(tooltip=title)
        elif tray is False:
            self.tray = None
        else:
            self.tray = tray
        if self.options.close_to_tray and self.tray is None:
            self.tray = TrayOptions(tooltip=title)
        self.menu = menu

    def run(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError(
                "pauri MVP currently supports Windows only "
                f"(got {sys.platform!r})"
            )

        # Must precede any pythonnet/CLR import in the Windows host.
        if not hasattr(sys, "coinit_flags"):
            sys.coinit_flags = 2  # COINIT_APARTMENTTHREADED

        install_window_commands(self.registry)

        from pauri.platforms.win.host import run_windows_app

        run_windows_app(self)
