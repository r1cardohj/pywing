from __future__ import annotations

from pathlib import Path

from pyw.frontend import frontend_url
from pyw.protocol import PYW_INDEX_URL
from pyw.project import DEFAULT_TOML


def test_frontend_url_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    monkeypatch.delenv("PYW_PROJECT_ROOT", raising=False)
    assert frontend_url(base_dir=tmp_path) == PYW_INDEX_URL


def test_frontend_url_dev(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PYW_DEV_URL", "http://127.0.0.1:5173")
    assert frontend_url(base_dir=tmp_path) == "http://127.0.0.1:5173"


def test_frontend_url_reads_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    (tmp_path / "src-pyw").mkdir()
    (tmp_path / "src-pyw" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pyw.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app").replace(
            'url = "pyw://localhost/"', 'url = "pyw://localhost/custom/"'
        ),
        encoding="utf-8",
    )
    assert frontend_url(base_dir=tmp_path) == "pyw://localhost/custom/"


def test_frontend_url_dev_beats_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PYW_DEV_URL", "http://127.0.0.1:5173")
    (tmp_path / "src-pyw").mkdir()
    (tmp_path / "src-pyw" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pyw.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app"),
        encoding="utf-8",
    )
    assert frontend_url(base_dir=tmp_path) == "http://127.0.0.1:5173"


def test_frontend_url_explicit_default_beats_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    (tmp_path / "src-pyw").mkdir()
    (tmp_path / "src-pyw" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pyw.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app"),
        encoding="utf-8",
    )
    assert frontend_url(default="about:blank", base_dir=tmp_path) == "about:blank"
