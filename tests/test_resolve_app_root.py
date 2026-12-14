from __future__ import annotations

from pathlib import Path

from pyw.project import resolve_app_root


def test_resolve_src_pyw_layout(tmp_path: Path) -> None:
    backend = tmp_path / "src-pyw"
    backend.mkdir()
    entry = backend / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()


def test_resolve_flat_nuitka_layout(tmp_path: Path) -> None:
    (tmp_path / "dist-frontend").mkdir()
    (tmp_path / "dist-frontend" / "index.html").write_text("<html></html>", encoding="utf-8")
    entry = tmp_path / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()


def test_resolve_nested_without_src_pyw_name(tmp_path: Path) -> None:
    nested = tmp_path / "pkg"
    nested.mkdir()
    (tmp_path / "pyw.toml").write_text("[app]\nname='x'\n", encoding="utf-8")
    entry = nested / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()
