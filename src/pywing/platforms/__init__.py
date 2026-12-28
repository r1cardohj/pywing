"""Select the platform backend. Public entry point used by ``App.run``."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from pywing.platforms.base import Host

if TYPE_CHECKING:
    from pywing.app import App

SUPPORTED_PLATFORMS = ("win32", "darwin", "linux")


def create_host(app: App) -> Host:
    """Instantiate the backend for the current OS.

    Backends are imported lazily so a platform's native dependencies are only
    needed on that platform.
    """
    if sys.platform == "win32":
        from pywing.platforms.win.host import WindowsHost

        return WindowsHost(app)

    if sys.platform == "darwin":
        from pywing.platforms.capabilities import NotSupportedError
        from pywing.ui.view import NativeView

        if isinstance(app.content, NativeView):
            raise NotSupportedError("NativeView is currently supported on Windows only")
        from pywing.platforms.mac.host import MacHost

        return MacHost(app)

    if sys.platform.startswith("linux"):
        from pywing.platforms.capabilities import NotSupportedError
        from pywing.ui.view import NativeView

        if isinstance(app.content, NativeView):
            raise NotSupportedError("NativeView is currently supported on Windows only")
        from pywing.platforms.linux.host import LinuxHost

        return LinuxHost(app)

    raise NotImplementedError(
        f"pywing has no backend for {sys.platform!r} yet "
        f"(supported: {', '.join(SUPPORTED_PLATFORMS)}). "
        "See pywing/platforms/base.py for the backend contract."
    )
