"""Select the platform backend. Public entry point used by ``App.run``."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from pauri.platforms.base import Host

if TYPE_CHECKING:
    from pauri.app import App

SUPPORTED_PLATFORMS = ("win32",)


def create_host(app: App) -> Host:
    """Instantiate the backend for the current OS.

    Backends are imported lazily so a platform's native dependencies are only
    needed on that platform.
    """
    if sys.platform == "win32":
        from pauri.platforms.win.host import WindowsHost

        return WindowsHost(app)

    raise NotImplementedError(
        f"pauri has no backend for {sys.platform!r} yet "
        f"(supported: {', '.join(SUPPORTED_PLATFORMS)}). "
        "See docs/cross-platform.md for the backend contract."
    )
