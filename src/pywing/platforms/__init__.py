"""Native-only platform host selection for the C++ app runner."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from pywing.platforms.base import Host

if TYPE_CHECKING:
    from pywing.app import App

SUPPORTED_PLATFORMS = ("win32", "darwin")


class _CppNativeHostAdapter:
    """Adapter wrapping the C++ host runner for ``App.run`` fallback paths."""

    def __init__(self, app: App) -> None:
        self.app = app

    def run(self) -> None:
        from pywing.host.app_runner import run_for_current_app

        run_for_current_app(self.app)


def create_host(app: App) -> Host:
    """Return the native C++ host adapter on Windows/macOS; Linux unsupported."""
    if sys.platform in SUPPORTED_PLATFORMS:
        return _CppNativeHostAdapter(app)  # type: ignore[return-value]
    if sys.platform.startswith("linux"):
        from pywing.platforms.capabilities import NotSupportedError
        from pywing.platforms.linux import SUPPORTED

        if not SUPPORTED:
            raise NotSupportedError(
                "Linux is not supported in pywing native-only builds"
            )
    raise NotImplementedError(
        f"pywing has no native backend for {sys.platform!r} "
        f"(supported: {', '.join(SUPPORTED_PLATFORMS)})"
    )
