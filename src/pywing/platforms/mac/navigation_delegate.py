"""WKNavigationDelegate — kept in its own module so importing WebKit
protocol metadata always precedes class definition without forcing
WebKit to load for NativeView-only apps."""

from __future__ import annotations

import logging

import objc
import WebKit as _webkit_metadata  # noqa: F401
from Foundation import NSObject

from pywing.platforms.mac.appkit_common import _navigation_url

logger = logging.getLogger("pywing.mac")


class NavigationDelegate(NSObject):
    def initWithHost_windowID_(self, host, window_id: int):
        self = objc.super(NavigationDelegate, self).init()
        if self is not None:
            self.host = host
            self.window_id = window_id
        return self

    def webView_didFinishNavigation_(self, webview, navigation) -> None:
        self.host.navigation_finished(self.window_id)

    def webView_didStartProvisionalNavigation_(self, webview, navigation) -> None:
        self.host.navigation_started(self.window_id)

    def webView_didFailProvisionalNavigation_withError_(self, webview, navigation, error) -> None:
        logger.error("WKWebView provisional navigation failed: %s", error)

    def webView_didFailNavigation_withError_(self, webview, navigation, error) -> None:
        logger.error("WKWebView navigation failed: %s", error)

    def webView_decidePolicyForNavigationAction_decisionHandler_(
        self, webview, action, decisionHandler
    ) -> None:
        url = _navigation_url(action)
        target = None
        try:
            target = action.targetFrame()
        except Exception:  # noqa: BLE001
            target = None
        if target is None:
            # New-window navigations are cancelled here; createWebView opens http(s).
            decisionHandler(0)
            return
        main = True
        try:
            main = bool(target.isMainFrame())
        except Exception:  # noqa: BLE001
            try:
                main = bool(target.mainFrame())
            except Exception:  # noqa: BLE001
                main = True
        if not main:
            decisionHandler(1)
            return
        if self.host.allow_navigation(url):
            decisionHandler(1)
        else:
            logger.warning("cancelled untrusted navigation")
            decisionHandler(0)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
        self, webview, configuration, action, features
    ):
        self.host.open_external_if_http(_navigation_url(action))
        return None
