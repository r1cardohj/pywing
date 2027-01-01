"""Open external URLs in the OS default browser."""

from __future__ import annotations

import logging
import webbrowser
from urllib.parse import urlparse

logger = logging.getLogger("pywing.shell")

_ALLOWED_SCHEMES = frozenset({"http", "https", "mailto"})


def open_external_url(url: str) -> bool:
    """Open an ``http``/``https``/``mailto`` URL externally; return success."""
    if not isinstance(url, str):
        return False
    text = url.strip()
    if not text:
        return False
    parsed = urlparse(text)
    scheme = (parsed.scheme or "").lower()
    if scheme not in _ALLOWED_SCHEMES:
        return False
    if scheme in {"http", "https"} and not parsed.netloc:
        return False
    if scheme == "mailto" and not parsed.path:
        return False
    try:
        return bool(webbrowser.open(text, new=2))
    except Exception:  # noqa: BLE001 — browser launch must not crash the app
        logger.exception("failed to open external URL")
        return False


__all__ = ["open_external_url"]
