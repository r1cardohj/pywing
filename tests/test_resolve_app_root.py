from __future__ import annotations

from pathlib import Path

from pywing.project import resolve_app_root


def test_resolve_src_pywing_layout(tmp_path: Path) -> None:
    backend = tmp_path / "src-pywing"
    backend.mkdir()
    entry = backend / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()


def test_resolve_flat_packaged_layout(tmp_path: Path) -> None:
    (tmp_path / "dist-frontend").mkdir()
    (tmp_path / "dist-frontend" / "index.html").write_text("<html></html>", encoding="utf-8")
    entry = tmp_path / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()


def test_resolve_explicit_static_layout(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[build]\nfrontend_dist = "src"\n', encoding="utf-8"
    )
    nested = tmp_path / "pkg"
    nested.mkdir()
    entry = nested / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()


def test_resolve_does_not_guess_src_without_config(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "index.html").write_text("<html></html>", encoding="utf-8")
    nested = tmp_path / "pkg"
    nested.mkdir()
    entry = nested / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == nested.resolve()


def test_resolve_nested_without_src_pywing_name(tmp_path: Path) -> None:
    nested = tmp_path / "pkg"
    nested.mkdir()
    (tmp_path / "pywing.toml").write_text("[app]\nname='x'\n", encoding="utf-8")
    entry = nested / "main.py"
    entry.write_text("pass\n", encoding="utf-8")
    assert resolve_app_root(entry) == tmp_path.resolve()
