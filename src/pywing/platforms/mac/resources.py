"""WKURLSchemeHandler for packaged ``pywing://`` frontend assets."""

from __future__ import annotations

import logging
from pathlib import Path

import objc
from Foundation import NSData, NSHTTPURLResponse, NSObject

from pywing.protocol import PYWING_CORS_ORIGIN, guess_mime, map_pywing_uri

logger = logging.getLogger("pywing.mac.resources")


class PywingSchemeHandler(NSObject):
    def initWithAssetRoot_(self, asset_root: Path):
        self = objc.super(PywingSchemeHandler, self).init()
        if self is not None:
            self.asset_root = asset_root
        return self

    @objc.python_method
    def _respond(self, task, *, status: int, mime: str, body: bytes) -> None:
        url = task.request().URL()
        response = NSHTTPURLResponse.alloc().initWithURL_statusCode_HTTPVersion_headerFields_(
            url,
            status,
            "HTTP/1.1",
            {
                "Content-Type": mime,
                "Content-Length": str(len(body)),
                "Access-Control-Allow-Origin": PYWING_CORS_ORIGIN,
                "Cache-Control": "no-cache",
            },
        )
        task.didReceiveResponse_(response)
        if body:
            task.didReceiveData_(NSData.dataWithBytes_length_(body, len(body)))
        task.didFinish()

    def webView_startURLSchemeTask_(self, webview, task) -> None:
        uri = str(task.request().URL().absoluteString())
        try:
            path = map_pywing_uri(uri, self.asset_root)
            if path is None or not path.is_file():
                self._respond(
                    task, status=404, mime="text/plain; charset=utf-8", body=b"Not Found"
                )
                return
            self._respond(task, status=200, mime=guess_mime(path), body=path.read_bytes())
        except Exception:  # noqa: BLE001 — report through WebKit, not the run loop
            logger.exception("pywing:// resource failed: %s", uri)
            self._respond(
                task,
                status=500,
                mime="text/plain; charset=utf-8",
                body=b"Internal Server Error",
            )

    def webView_stopURLSchemeTask_(self, webview, task) -> None:
        # Files are read synchronously and no per-task state is retained.
        pass
