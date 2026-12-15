"""Custom ``pywing://`` asset protocol helpers."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlparse

PYWING_SCHEME = "pywing"
PYWING_HOST = "localhost"
PYWING_ORIGIN = f"{PYWING_SCHEME}://{PYWING_HOST}"
PYWING_INDEX_URL = f"{PYWING_ORIGIN}/"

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


def is_pywing_url(url: str) -> bool:
    return urlparse(url.strip()).scheme == PYWING_SCHEME


def guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _EXTRA_MIME:
        return _EXTRA_MIME[ext]
    mime, _ = mimetypes.guess_type(str(path))
    return mime or "application/octet-stream"


def resolve_asset_root(base_dir: Path) -> Path:
    """Directory that ``pywing://localhost/`` maps onto."""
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


def resolve_url(url: str, base_dir: Path) -> str:
    """Resolve an app URL to an absolute http(s)/pywing/file/about URI."""
    raw = url.strip()
    if not raw:
        return "about:blank"

    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https", "about", "data", PYWING_SCHEME, "file"}:
        return raw

    path = Path(raw)
    path = path.resolve() if path.is_absolute() else (base_dir / path).resolve()

    if path.is_file() and path.suffix.lower() in {".html", ".htm"}:
        try:
            asset_root = resolve_asset_root(base_dir)
            rel = path.resolve().relative_to(asset_root)
            return f"{PYWING_ORIGIN}/{rel.as_posix()}"
        except (FileNotFoundError, ValueError):
            pass

    if path.is_dir() and (path / "index.html").is_file():
        try:
            if path.resolve() == resolve_asset_root(base_dir):
                return PYWING_INDEX_URL
        except FileNotFoundError:
            pass

    if not path.exists():
        hint = ""
        if "dist-frontend" in str(path).replace("\\", "/"):
            hint = (
                " Run `pywing build` without --skip-frontend, or confirm "
                "dist-frontend was bundled into the app."
            )
        raise FileNotFoundError(f"UI path does not exist: {path}.{hint}")

    # pathlib's as_uri avoids urllib.request (and its OpenSSL dependency).
    return path.resolve().as_uri()


def map_pywing_uri(uri: str, asset_root: Path) -> Path | None:
    """Map ``pywing://localhost/...`` to a file under ``asset_root``.

    Returns ``None`` for non-pywing URIs or path-traversal attempts.
    """
    parsed = urlparse(uri.strip())
    if parsed.scheme != PYWING_SCHEME:
        return None

    host = (parsed.hostname or "").lower()
    if host and host != PYWING_HOST:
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
