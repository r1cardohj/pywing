"""Custom ``pauri://`` asset protocol helpers."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlparse

PAURI_SCHEME = "pauri"
PAURI_HOST = "localhost"
PAURI_ORIGIN = f"{PAURI_SCHEME}://{PAURI_HOST}"
PAURI_INDEX_URL = f"{PAURI_ORIGIN}/"

_EXTRA_MIME = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".wasm": "application/wasm",
    ".map": "application/json",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".ico": "image/x-icon",
}


def is_pauri_url(url: str) -> bool:
    return urlparse(url.strip()).scheme == PAURI_SCHEME


def guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _EXTRA_MIME:
        return _EXTRA_MIME[ext]
    mime, _ = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


def resolve_asset_root(base_dir: Path) -> Path:
    """Directory that ``pauri://localhost/`` maps onto."""
    candidates = (
        base_dir / "dist-frontend",
        base_dir / "ui",
        base_dir,
    )
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    raise FileNotFoundError(
        f"No index.html under {base_dir / 'dist-frontend'} "
        f"(or ui/ / base_dir). Build the frontend first."
    )


def map_pauri_uri(uri: str, asset_root: Path) -> Path | None:
    """Map ``pauri://localhost/...`` to a file under ``asset_root``.

    Returns ``None`` for non-pauri URIs or path-traversal attempts.
    """
    parsed = urlparse(uri.strip())
    if parsed.scheme != PAURI_SCHEME:
        return None

    host = (parsed.hostname or "").lower()
    if host and host != PAURI_HOST:
        return None

    raw_path = unquote(parsed.path or "/")
    if not raw_path or raw_path.endswith("/"):
        raw_path = (raw_path or "/") + "index.html"
    rel = raw_path.lstrip("/")
    if not rel or rel.endswith("/"):
        rel = f"{rel}index.html" if rel else "index.html"

    root = asset_root.resolve()
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate
