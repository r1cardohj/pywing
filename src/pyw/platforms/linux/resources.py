"""WebKitGTK URI scheme handler for packaged ``pyw://`` frontend assets."""

from __future__ import annotations

import logging
from pathlib import Path

from gi.repository import Gio, GLib, WebKit2

from pyw.protocol import guess_mime, map_pyw_uri

logger = logging.getLogger("pyw.linux.resources")


class PywSchemeHandler:
    """Serve ``pyw://`` requests from an on-disk asset root."""

    def __init__(self, asset_root: Path) -> None:
        self.asset_root = asset_root

    def register(self, context: WebKit2.WebContext) -> None:
        context.register_uri_scheme("pyw", self.handle_request)

    def handle_request(self, request: WebKit2.URISchemeRequest) -> None:
        uri = request.get_uri()
        try:
            path = map_pyw_uri(uri, self.asset_root)
            if path is None or not path.is_file():
                self._finish(
                    request,
                    status=404,
                    mime="text/plain; charset=utf-8",
                    body=b"Not Found",
                )
                return
            self._finish(
                request,
                status=200,
                mime=guess_mime(path),
                body=path.read_bytes(),
            )
        except Exception:  # noqa: BLE001 — report through WebKit, not the main loop
            logger.exception("pyw:// resource failed: %s", uri)
            self._finish(
                request,
                status=500,
                mime="text/plain; charset=utf-8",
                body=b"Internal Server Error",
            )

    @staticmethod
    def _finish(
        request: WebKit2.URISchemeRequest,
        *,
        status: int,
        mime: str,
        body: bytes,
    ) -> None:
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(body))
        if hasattr(request, "finish_with_response") and hasattr(WebKit2, "URISchemeResponse"):
            response = WebKit2.URISchemeResponse.new(stream, len(body))
            response.set_status(status, None)
            response.set_content_type(mime)
            request.finish_with_response(response)
            return
        request.finish(stream, len(body), mime)
