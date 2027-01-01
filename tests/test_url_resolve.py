from __future__ import annotations

from pathlib import Path

import pytest

from pywing.protocol import (
    PYWING_INDEX_URL,
    PYWING_ORIGIN,
    is_pywing_url,
    resolve_url,
)


def test_resolve_http_and_special_scheme_passthrough() -> None:
    for url in (
        "https://example.com/x",
        "http://127.0.0.1:5173/",
        "about:blank",
        "data:text/html,hi",
        "pywing://localhost/index.html",
        "file:///tmp/index.html",
    ):
        assert resolve_url(url, Path.cwd()) == url


def test_resolve_empty_url_returns_about_blank() -> None:
    assert resolve_url("   ", Path.cwd()) == "about:blank"


def test_resolve_local_file_maps_under_asset_root(tmp_path: Path) -> None:
    html = tmp_path / "index.html"
    html.write_text("<html></html>", encoding="utf-8")
    uri = resolve_url("index.html", tmp_path, asset_root=tmp_path)
    assert uri == f"{PYWING_ORIGIN}/index.html"


def test_resolve_asset_root_directory_maps_to_index_url(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    assert resolve_url(str(tmp_path), tmp_path, asset_root=tmp_path) == PYWING_INDEX_URL


def test_resolve_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        resolve_url("missing/index.html", tmp_path)


def test_is_pywing_url() -> None:
    assert is_pywing_url("pywing://localhost/") is True
    assert is_pywing_url("  pywing://localhost/index.html ") is True
    assert is_pywing_url("https://localhost/") is False
