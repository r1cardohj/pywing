"""Custom ``pywing://`` asset protocol helpers."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlparse

PYWING_SCHEME = "pywing"
PYWING_HOST = "localhost"
PYWING_ORIGIN = f"{PYWING_SCHEME}://{PYWING_HOST}"
PYWING_INDEX_URL = f"{PYWING_ORIGIN}/"
# Packaged pages are served from this origin; do not widen CORS to "*".
PYWING_CORS_ORIGIN = PYWING_ORIGIN

# Reserved trusted path for the bundled updater window (served from pywing assets).
UPDATER_ASSETS_PREFIX = "__pywing_updater__"
UPDATER_WINDOW_URL = f"{PYWING_ORIGIN}/{UPDATER_ASSETS_PREFIX}/index.html"
_UPDATER_ASSET_FILES = frozenset({"index.html", "updater.css", "updater.js", "icon.png"})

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


def resolve_asset_root(
    base_dir: Path, frontend_dist: str | Path = "dist-frontend"
) -> Path:
    """Directory that ``pywing://localhost/`` maps onto.

    Resolution is explicit: ``frontend_dist`` comes from ``[build]
    frontend_dist`` in ``pywing.toml`` (default ``dist-frontend``).
    """
    root = Path(frontend_dist)
    if not root.is_absolute():
        root = base_dir / root
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise FileNotFoundError(
            f"frontend entry not found: {index}. Set [build] frontend_dist in "
            "pywing.toml to the directory containing index.html (for example "
            "'dist-frontend' or 'src'), and build the frontend first."
        )
    return root


def resolve_url(
    url: str, base_dir: Path, *, asset_root: Path | None = None
) -> str:
    """Resolve an app URL to an absolute http(s)/pywing/file/about URI."""
    raw = url.strip()
    if not raw:
        return "about:blank"

    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https", "about", "data", PYWING_SCHEME, "file"}:
        return raw

    path = Path(raw)
    path = path.resolve() if path.is_absolute() else (base_dir / path).resolve()

    if (
        asset_root is not None
        and path.is_file()
        and path.suffix.lower() in {".html", ".htm"}
    ):
        try:
            rel = path.resolve().relative_to(asset_root.resolve())
            return f"{PYWING_ORIGIN}/{rel.as_posix()}"
        except ValueError:
            pass

    if (
        asset_root is not None
        and path.is_dir()
        and (path / "index.html").is_file()
        and path.resolve() == asset_root.resolve()
    ):
        return PYWING_INDEX_URL

    if not path.exists():
        hint = ""
        if "dist-frontend" in str(path).replace("\\", "/"):
            hint = (
                " Run `pywing build` without --skip-frontend, or confirm "
                "frontend_dist was bundled into the app."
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

    if rel == UPDATER_ASSETS_PREFIX:
        rel = f"{UPDATER_ASSETS_PREFIX}/index.html"
    if rel.startswith(UPDATER_ASSETS_PREFIX + "/"):
        name = rel[len(UPDATER_ASSETS_PREFIX) + 1 :]
        if name not in _UPDATER_ASSET_FILES:
            return None
        builtin_root = (Path(__file__).resolve().parent / "assets" / "updater").resolve()
        return (builtin_root / name).resolve()

    root = asset_root.resolve()
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate
