from __future__ import annotations

from pathlib import Path

import pytest

from pauri.frontend import frontend_url
from pauri.platforms.win.host import resolve_url
from pauri.protocol import (
    PAURI_INDEX_URL,
    guess_mime,
    map_pauri_uri,
    resolve_asset_root,
)


def _frontend_tree(root: Path) -> Path:
    dist = root / "dist-frontend"
    dist.mkdir()
    (dist / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    assets = dist / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def test_frontend_url_default_is_pauri(monkeypatch) -> None:
    monkeypatch.delenv("PAURI_DEV_URL", raising=False)
    assert frontend_url() == PAURI_INDEX_URL


def test_resolve_asset_root(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert resolve_asset_root(tmp_path) == dist.resolve()


def test_map_pauri_uri(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    index = map_pauri_uri("pauri://localhost/", dist)
    assert index == dist / "index.html"
    js = map_pauri_uri("pauri://localhost/assets/app.js", dist)
    assert js == dist / "assets" / "app.js"


def test_map_pauri_blocks_traversal(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert map_pauri_uri("pauri://localhost/../secret.txt", dist) is None


def test_map_rejects_other_host(tmp_path: Path) -> None:
    dist = _frontend_tree(tmp_path)
    assert map_pauri_uri("pauri://evil/index.html", dist) is None


def test_guess_mime() -> None:
    assert guess_mime(Path("x.js")) == "text/javascript"
    assert guess_mime(Path("x.css")) == "text/css"
    assert guess_mime(Path("x.html")) == "text/html"


def test_resolve_url_to_pauri(tmp_path: Path) -> None:
    _frontend_tree(tmp_path)
    uri = resolve_url("dist-frontend/index.html", tmp_path)
    assert uri == "pauri://localhost/index.html"
    assert resolve_url("pauri://localhost/", tmp_path) == "pauri://localhost/"


def test_resolve_url_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        resolve_url("dist-frontend/index.html", tmp_path)
