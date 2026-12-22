"""WebKitGTK URI scheme handler for packaged ``pywing://`` frontend assets."""

from __future__ import annotations

import logging
from pathlib import Path

from gi.repository import Gio, GLib, WebKit2

from pywing.protocol import PYWING_CORS_ORIGIN, guess_mime, map_pywing_uri

logger = logging.getLogger("pywing.linux.resources")


class PywingSchemeHandler:
    """Serve ``pywing://`` requests from an on-disk asset root."""

    def __init__(self, asset_root: Path) -> None:
        self.asset_root = asset_root
        self._context: WebKit2.WebContext | None = None

    def register(self, context: WebKit2.WebContext) -> None:
        # Keep the WebContext wrapper alive until interpreter shutdown. If it
        # is collected early, WebKitGTK releases the default context in C exit
        # handlers after Python finalization and calls back into the freed
        # interpreter while tearing down the scheme callback (segfault).
        self._context = context
        context.register_uri_scheme("pywing", self.handle_request)

    def handle_request(self, request: WebKit2.URISchemeRequest) -> None:
        uri = request.get_uri()
        try:
            path = map_pywing_uri(uri, self.asset_root)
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
            logger.exception("pywing:// resource failed: %s", uri)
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
            try:
                headers = response.get_http_headers()
                if headers is None:
                    from gi.repository import Soup

                    headers = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
                    response.set_http_headers(headers)
                headers.append("Access-Control-Allow-Origin", PYWING_CORS_ORIGIN)
                headers.append("Cache-Control", "no-cache")
            except Exception:  # noqa: BLE001 — older WebKitGTK may lack header APIs
                pass
            request.finish_with_response(response)
            return
        request.finish(stream, len(body), mime)
