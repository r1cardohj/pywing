from __future__ import annotations

from pathlib import Path

import pytest

from pywing import App
from pywing.commands import CommandRegistry
from pywing.ipc import IpcRouter
from pywing.project import ConfigError, load_project
from pywing.protocol import map_pywing_uri, resolve_url
from pywing.security import (
    SecurityPolicy,
    UntrustedUrlError,
    drop_untrusted_ipc,
    handle_new_window,
    has_url_scheme,
    origin_of,
    require_loopback_dev_url,
    resolve_trusted_url,
)


def _write_project(root: Path, toml: str) -> None:
    (root / "src-pywing").mkdir(parents=True)
    (root / "src-pywing" / "main.py").write_text("# entry\n", encoding="utf-8")
    (root / "pywing.toml").write_text(toml, encoding="utf-8")


def test_default_trusted_origins(monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    policy = SecurityPolicy()
    assert policy.is_trusted_url("pywing://localhost/")
    assert policy.is_trusted_url("pywing://localhost/index.html")
    assert policy.is_trusted_url("about:blank")
    assert not policy.is_trusted_url("https://example.com")
    assert not policy.is_trusted_url("http://127.0.0.1:5173")
    assert not policy.is_trusted_url("file:///tmp/index.html")
    assert not policy.is_trusted_url("data:text/html,hi")
    assert not policy.is_trusted_url("javascript:alert(1)")
    assert not policy.is_trusted_url("pywing://evil/")


def test_loopback_trusted_only_in_dev(monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV", "1")
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    policy = SecurityPolicy()
    assert policy.is_trusted_url("http://127.0.0.1:5173/src/main.js")
    assert not policy.is_trusted_url("http://localhost:5173/")
    assert not policy.is_trusted_url("http://127.0.0.1:5174/")
    assert not policy.is_trusted_url("https://example.com")


def test_allowlisted_remote_origin_is_trusted(monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    policy = SecurityPolicy.from_origins(["https://app.example.com"])
    assert policy.is_trusted_url("https://app.example.com/dashboard")
    assert not policy.is_trusted_url("https://other.example.com/")
    assert policy.ipc_allowed("https://app.example.com/x")


def test_ipc_denies_missing_or_untrusted_origin(monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    policy = SecurityPolicy()
    assert policy.ipc_allowed("pywing://localhost/")
    assert not policy.ipc_allowed(None)
    assert not policy.ipc_allowed("")
    assert not policy.ipc_allowed("https://example.com")
    assert drop_untrusted_ipc("https://example.com", policy) is True
    assert drop_untrusted_ipc("pywing://localhost/", policy) is False


def test_new_window_opens_only_http(monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        "pywing.security.webbrowser.open",
        lambda url, new=2: opened.append(url) or True,
    )
    handle_new_window("https://example.com/docs")
    handle_new_window("file:///tmp/x")
    handle_new_window("javascript:alert(1)")
    assert opened == ["https://example.com/docs"]


def test_origin_of_normalizes_default_ports() -> None:
    assert origin_of("https://App.Example.COM/path") == "https://app.example.com"
    assert origin_of("http://127.0.0.1:5173/x") == "http://127.0.0.1:5173"
    assert origin_of("about:blank") == "about:blank"


def test_remote_dev_url_is_rejected() -> None:
    with pytest.raises(UntrustedUrlError, match="loopback"):
        require_loopback_dev_url("https://example.com")


def test_window_url_uses_same_allowlist(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    html = tmp_path / "index.html"
    html.write_text("<html></html>", encoding="utf-8")
    trusted = resolve_trusted_url(
        "index.html", tmp_path, asset_root=tmp_path, policy=SecurityPolicy()
    )
    assert trusted == "pywing://localhost/index.html"
    with pytest.raises(UntrustedUrlError):
        resolve_trusted_url(
            "https://example.com",
            tmp_path,
            policy=SecurityPolicy(),
        )


def test_resolve_url_still_passes_remote_through() -> None:
    assert resolve_url("https://example.com/x", Path.cwd()) == "https://example.com/x"


def test_pywing_traversal_still_blocked(tmp_path: Path) -> None:
    dist = tmp_path / "dist-frontend"
    dist.mkdir()
    (dist / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    assert map_pywing_uri("pywing://localhost/../secret.txt", dist) is None


def test_ipc_omits_traceback_unless_debug() -> None:
    registry = CommandRegistry()

    def boom() -> None:
        raise RuntimeError("nope")

    registry.register("boom", boom)
    production = IpcRouter(registry)
    reply = production.handle_message({"id": "1", "cmd": "boom", "args": {}})
    assert reply["ok"] is False
    assert reply["error"] == "nope"
    assert "traceback" not in reply

    debug = IpcRouter(registry, debug=True)
    debug_reply = debug.handle_message({"id": "2", "cmd": "boom", "args": {}})
    assert debug_reply["ok"] is False
    assert "traceback" in debug_reply
    assert "RuntimeError: nope" in debug_reply["traceback"]


def test_trusted_origin_still_dispatches() -> None:
    registry = CommandRegistry()
    registry.register("ping", lambda: "pong")
    router = IpcRouter(registry)
    reply = router.handle_message({"id": "1", "cmd": "ping", "args": {}})
    assert reply == {"id": "1", "ok": True, "result": "pong"}


def test_load_project_rejects_remote_app_url(tmp_path: Path) -> None:
    _write_project(
        tmp_path,
        '[app]\nname = "remote"\nui = "web"\nentry = "src-pywing/main.py"\n'
        'url = "https://example.com"\n',
    )
    with pytest.raises(ConfigError, match=r"\[app\]\.url"):
        load_project(tmp_path)


def test_load_project_accepts_allowlisted_app_url(tmp_path: Path) -> None:
    _write_project(
        tmp_path,
        '[app]\nname = "remote"\nentry = "src-pywing/main.py"\n'
        'url = "https://app.example.com/ui"\n\n'
        '[security]\nremote_origins = ["https://app.example.com"]\n',
    )
    project = load_project(tmp_path)
    assert project.url == "https://app.example.com/ui"
    assert project.remote_origins == ("https://app.example.com",)


def test_load_project_rejects_non_loopback_dev_url(tmp_path: Path) -> None:
    _write_project(
        tmp_path,
        '[app]\nname = "dev"\nentry = "src-pywing/main.py"\n\n'
        '[build]\ndev_url = "http://example.com:5173"\n',
    )
    with pytest.raises(ConfigError, match="loopback"):
        load_project(tmp_path)


def test_windows_drive_paths_are_not_url_schemes() -> None:
    path = r"D:\a\pywing\pywing\.smoke-ui.html"
    assert not has_url_scheme(path)
    assert origin_of(path) is None
    assert has_url_scheme("file:///tmp/index.html")
    assert has_url_scheme("https://example.com")


def test_app_accepts_windows_drive_path(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    monkeypatch.delenv("PYWING_DEV", raising=False)
    app = App(base_dir=tmp_path, url=r"D:\a\pywing\pywing\.smoke-ui.html")
    assert app.options.url.endswith(".smoke-ui.html")


def test_app_rejects_file_url_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    monkeypatch.delenv("PYWING_DEV", raising=False)
    html = tmp_path / "index.html"
    html.write_text("<h1>hi</h1>", encoding="utf-8")
    with pytest.raises(UntrustedUrlError, match="not trusted"):
        App(base_dir=tmp_path, url=html.as_uri())


def test_resolve_trusted_url_maps_local_html_under_asset_root(tmp_path: Path) -> None:
    dist = tmp_path / "ui"
    dist.mkdir()
    html = dist / "index.html"
    html.write_text("<h1>ok</h1>", encoding="utf-8")
    assert (
        resolve_trusted_url(str(html), tmp_path, asset_root=dist)
        == "pywing://localhost/index.html"
    )
    with pytest.raises(UntrustedUrlError, match="file:"):
        resolve_trusted_url(str(html), tmp_path)


def test_app_rejects_remote_url_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    monkeypatch.delenv("PYWING_DEV", raising=False)
    with pytest.raises(UntrustedUrlError, match="not trusted"):
        App(base_dir=tmp_path, url="https://example.com")


def test_app_accepts_loopback_dev_url(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV", "1")
    monkeypatch.setenv("PYWING_DEV_URL", "http://127.0.0.1:5173")
    app = App(base_dir=tmp_path, url="pywing://localhost/")
    assert app.options.url == "http://127.0.0.1:5173"


def test_app_rejects_remote_pywing_dev_url(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV_URL", "https://example.com")
    with pytest.raises(UntrustedUrlError, match="loopback"):
        App(base_dir=tmp_path, url="pywing://localhost/")
