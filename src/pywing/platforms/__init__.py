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
        class _WindowsHost:
            def __init__(self, app: App) -> None:
                self.app = app

            def run(self) -> None:
                from pywing.content import WebView
                from pywing.ui.view import NativeView

                if isinstance(self.app.content, WebView):
                    from pywing.host.webview_runner import run_for_current_app
                elif isinstance(self.app.content, NativeView):
                    from pywing.host.app_runner import run_for_current_app
                else:
                    raise TypeError("unsupported app content")
                run_for_current_app(self.app)

        return _WindowsHost(app)  # type: ignore[return-value]

    if sys.platform == "darwin":
        from pywing.platforms.mac.host import MacHost

        return MacHost(app)

    if sys.platform.startswith("linux"):
        from pywing.platforms.capabilities import NotSupportedError
        from pywing.ui.view import NativeView

        if isinstance(app.content, NativeView):
            raise NotSupportedError("NativeView is currently supported on Windows and macOS only")
        from pywing.platforms.linux.host import LinuxHost

        return LinuxHost(app)

    raise NotImplementedError(
        f"pywing has no backend for {sys.platform!r} yet "
        f"(supported: {', '.join(SUPPORTED_PLATFORMS)}). "
        "See pywing/platforms/base.py for the backend contract."
    )
