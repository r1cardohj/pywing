from __future__ import annotations

from pathlib import Path

from pywing.frontend import frontend_url
from pywing.project import DEFAULT_TOML
from pywing.protocol import PYWING_INDEX_URL


def test_frontend_url_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    monkeypatch.delenv("PYWING_PROJECT_ROOT", raising=False)
    assert frontend_url(base_dir=tmp_path) == PYWING_INDEX_URL


def test_frontend_url_dev(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    assert frontend_url(base_dir=tmp_path) == "http://127.0.0.1:5173"


def test_frontend_url_reads_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app").replace(
            'ui = "native"', 'ui = "web"\nurl = "pywing://localhost/custom/"'
        ),
        encoding="utf-8",
    )
    assert frontend_url(base_dir=tmp_path) == "pywing://localhost/custom/"


def test_frontend_url_dev_beats_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app").replace('ui = "native"', 'ui = "web"'),
        encoding="utf-8",
    )
    assert frontend_url(base_dir=tmp_path) == "http://127.0.0.1:5173"


def test_frontend_url_explicit_default_beats_toml(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="url-app", title="url-app").replace('ui = "native"', 'ui = "web"'),
        encoding="utf-8",
    )
    assert frontend_url(default="about:blank", base_dir=tmp_path) == "about:blank"
