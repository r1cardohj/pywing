from __future__ import annotations

from pathlib import Path

import pytest

from pyw.frontend import frontend_url
from pyw.protocol import (
    PYW_INDEX_URL,
    guess_mime,
    map_pyw_uri,
    resolve_asset_root,
    resolve_url,
)


def _frontend_tree(root: Path) -> Path:
    dist = root / "dist-frontend"
    dist.mkdir()
    (dist / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    assets = dist / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def test_frontend_url_default_is_pyw(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    monkeypatch.delenv("PYW_PROJECT_ROOT", raising=False)
    assert frontend_url(base_dir=tmp_path) == PYW_INDEX_URL


def test_resolve_asset_root(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert resolve_asset_root(tmp_path) == dist.resolve()


def test_map_pyw_uri(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    index = map_pyw_uri("pyw://localhost/", dist)
    assert index == dist / "index.html"
    js = map_pyw_uri("pyw://localhost/assets/app.js", dist)
    assert js == dist / "assets" / "app.js"


def test_map_pyw_blocks_traversal(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert map_pyw_uri("pyw://localhost/../secret.txt", dist) is None


def test_map_rejects_other_host(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert map_pyw_uri("pyw://evil/index.html", dist) is None


def test_guess_mime() -> None:
    assert guess_mime(Path("x.js")) == "text/javascript"
    assert guess_mime(Path("x.css")) == "text/css"
    assert guess_mime(Path("x.html")) == "text/html"


def test_resolve_url_to_pyw(tmp_path: Path) -> None:
    _frontend_tree(tmp_path)
    uri = resolve_url("dist-frontend/index.html", tmp_path)
    assert uri == "pyw://localhost/index.html"
    assert resolve_url("pyw://localhost/", tmp_path) == "pyw://localhost/"


def test_resolve_url_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        resolve_url("dist-frontend/index.html", tmp_path)
