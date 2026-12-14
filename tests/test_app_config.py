from __future__ import annotations

from pathlib import Path

from pyw import App
from pyw.project import DEFAULT_TOML


def _write_project(root: Path, *, title: str = "From Toml", width: int = 720, height: int = 480, url: str = "pyw://localhost/") -> None:
    (root / "src-pyw").mkdir(parents=True)
    (root / "src-pyw" / "main.py").write_text("# entry\n", encoding="utf-8")
    (root / "pyw.toml").write_text(
        DEFAULT_TOML.format(name=root.name, title=title)
        .replace("width = 960", f"width = {width}")
        .replace("height = 640", f"height = {height}")
        .replace('url = "pyw://localhost/"', f'url = "{url}"'),
        encoding="utf-8",
    )


def test_app_reads_window_fields_from_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    _write_project(tmp_path, title="Config App", width=800, height=500, url="pyw://localhost/app/")
    app = App(base_dir=tmp_path)
    assert app.options.title == "Config App"
    assert app.options.width == 800
    assert app.options.height == 500
    assert app.options.url == "pyw://localhost/app/"


def test_app_kwargs_override_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    _write_project(tmp_path)
    app = App(
        title="Explicit",
        width=1024,
        height=768,
        url="about:blank",
        base_dir=tmp_path,
    )
    assert app.options.title == "Explicit"
    assert app.options.width == 1024
    assert app.options.height == 768
    assert app.options.url == "about:blank"


def test_app_defaults_without_toml(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYW_DEV_URL", raising=False)
    monkeypatch.delenv("PYW_PROJECT_ROOT", raising=False)
    app = App(base_dir=tmp_path)
    assert app.options.title == "pyw"
    assert app.options.width == 960
    assert app.options.height == 640
    assert app.options.url == "pyw://localhost/"


def test_app_dev_url_env_beats_explicit_url(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYW_DEV_URL", "http://127.0.0.1:5173")
    _write_project(tmp_path)
    app = App(url="pyw://localhost/", base_dir=tmp_path)
    assert app.options.url == "http://127.0.0.1:5173"
