"""Select the platform backend. Public entry point used by ``App.run``."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from pyw.platforms.base import Host

if TYPE_CHECKING:
    from pyw.app import App

SUPPORTED_PLATFORMS = ("win32", "darwin", "linux")


def create_host(app: App) -> Host:
    """Instantiate the backend for the current OS.

    Backends are imported lazily so a platform's native dependencies are only
    needed on that platform.
    """
    if sys.platform == "win32":
        from pyw.platforms.win.host import WindowsHost

        return WindowsHost(app)

    if sys.platform == "darwin":
        from pyw.platforms.mac.host import MacHost

        return MacHost(app)

    if sys.platform.startswith("linux"):
        from pyw.platforms.linux.host import LinuxHost

        return LinuxHost(app)

    raise NotImplementedError(
        f"pyw has no backend for {sys.platform!r} yet "
        f"(supported: {', '.join(SUPPORTED_PLATFORMS)}). "
        "See docs/cross-platform.md for the backend contract."
    )
