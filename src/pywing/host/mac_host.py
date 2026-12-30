"""Thin compatibility wrapper routing macOS apps into the C++ host runners."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pywing.platforms.base import Host

if TYPE_CHECKING:
    from pywing.app import App


class MacHost(Host):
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


__all__ = ["MacHost"]
