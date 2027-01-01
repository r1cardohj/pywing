from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pywing.plugins.updater as updater_mod
from pywing.plugins.updater import (
    updater,
)
from pywing.protocol import UPDATER_WINDOW_URL, map_pywing_uri
from pywing.update_manifest import (
    MANIFEST_SCHEMA_VERSION,
    UpdateManifestError,
    generate_keypair,
    sha256_file,
    sign_manifest,
    update_platform_tokens,
    verify_manifest,
)
from pywing.window import WindowNotFoundError
from pywing.window_api import install_window_controller, reset_window_controller


class _HttpState:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.hits: dict[str, int] = {}
        self.slow_started: threading.Event | None = None
        self.slow_chunks = 1


@pytest.fixture
def local_http(monkeypatch):
    state = _HttpState()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            body = state.files.get(path)
            state.hits[path] = state.hits.get(path, 0) + 1
            if body is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                if path == "/slow.exe" and state.slow_started is not None:
                    chunk_size = max(1, len(body) // max(1, state.slow_chunks))
                    sent = 0
                    first = True
                    while sent < len(body):
                        piece = body[sent : sent + chunk_size]
                        self.wfile.write(piece)
                        self.wfile.flush()
                        sent += len(piece)
                        if first:
                            state.slow_started.set()
                            first = False
                        threading.Event().wait(0.005)
                else:
                    self.wfile.write(body)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}/"
    yield base_url, state
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


@pytest.fixture
def keypair():
    return generate_keypair()


@pytest.fixture
def env_ready(monkeypatch, tmp_path):
    monkeypatch.setenv("PYWING_UPDATER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)


def _make_plugin(keypair, base_url, version="1.0.0", **extra):
    opts = {
        "public_key": keypair[1],
        "url": base_url,
        "version": version,
        "app_id": "com.pywing.test",
        "auto_check": False,
        "timeout": 5.0,
    }
    opts.update(extra)
    return updater(**opts)


def _sign_feed(keypair, version, asset: bytes, *, asset_url="demo-setup.exe", notes="", **overrides):
    plat, arch = update_platform_tokens()
    payload = {
        "schema": MANIFEST_SCHEMA_VERSION,
        "app_id": "com.pywing.test",
        "channel": "stable",
        "platform": plat,
        "arch": arch,
        "version": version,
        "published_at": "2026-12-25T00:00:00Z",
        "kind": "inno-installer",
        "url": asset_url,
        "size": len(asset),
        "sha256": hashlib.sha256(asset).hexdigest(),
    }
    if notes:
        payload["notes"] = notes
    payload.update(overrides)
    return sign_manifest(payload, keypair[0])


def test_check_available_and_events(local_http, keypair, env_ready, tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr(updater_mod, "emit", lambda name, payload: events.append((name, payload)) or True)
    asset = b"installer-bytes-1"
    feed = _sign_feed(keypair, "1.1.0", asset, notes="## Fixed\n- crash on exit")
    _publish_root(local_http, asset, feed)

    plugin = _make_plugin(keypair, base_url_root(local_http), app_id="com.pywing.test")
    plugin.on_startup(SimpleNamespace(base_dir=tmp_path))
    try:
        result = plugin.check(user_initiated=True)
        assert result["state"] == "available"
        assert result["availableVersion"] == "1.1.0"
        assert result["version"] == "1.0.0"
        assert result["notes"] == "## Fixed\n- crash on exit"
        assert result["canInstall"] is False  # unpackaged test dir
        states = [p["state"] for n, p in events if n == updater_mod.UPDATER_EVENT]
        assert "checking" in states and "available" in states
    finally:
        plugin.on_shutdown()


def base_url_root(http):
    return http[0]


def _publish_root(http, asset, feed):
    _base, state = http
    plat, arch = update_platform_tokens()
    state.files[f"/update-{plat}-{arch}.json"] = json.dumps(feed).encode("utf-8")
    if feed["url"].startswith("http"):
        return
    state.files["/" + feed["url"].split("/")[-1]] = asset


def test_check_up_to_date_for_equal_or_older_and_rollback_blocked(local_http, keypair, env_ready, tmp_path):
    asset = b"bin"
    for remote_version in ("1.0.0", "0.9.9"):
        _publish_root(local_http, asset, _sign_feed(keypair, remote_version, asset))
        plugin = _make_plugin(keypair, base_url_root(local_http))
        try:
            res = plugin.check()
            assert res["state"] == "up-to-date"
            assert res["availableVersion"] is None
            ins = plugin.install()
            assert ins["state"] == "error"
            assert "no downloaded" in ins["error"]
        finally:
            plugin.on_shutdown()


def test_failed_or_wrong_identity_check_clears_pending(local_http, keypair, env_ready, tmp_path):
    asset = b"valid"
    _publish_root(local_http, asset, _sign_feed(keypair, "1.1.0", asset))
    plugin = _make_plugin(keypair, base_url_root(local_http))
    try:
        assert plugin.check()["state"] == "available"
        bad = _sign_feed(keypair, "1.2.0", asset, app_id="com.other.app")
        _base, state = local_http
        plat, arch = update_platform_tokens()
        state.files[f"/update-{plat}-{arch}.json"] = json.dumps(bad).encode("utf-8")

        res = plugin.check()
        assert res["state"] == "error"
        dl = plugin.download()
        assert dl["state"] == "error" and "no verified update" in dl["error"]
    finally:
        plugin.on_shutdown()


def test_signed_manifest_with_insecure_asset_url_rejected_at_check(local_http, keypair, env_ready, tmp_path):
    asset = b"abc"
    feed = _sign_feed(keypair, "1.1.0", asset, url="http://evil.example.com/payload.exe")
    _publish_root(local_http, asset, feed)
    plugin = _make_plugin(keypair, base_url_root(local_http))
    try:
        res = plugin.check()
        assert res["state"] == "error"
        assert "url" in res["error"].lower()
    finally:
        plugin.on_shutdown()


def test_skip_version_and_automatic_preferences_persist(local_http, keypair, env_ready, tmp_path):
    asset = b"x"
    base = base_url_root(local_http)
    _publish_root(local_http, asset, _sign_feed(keypair, "1.1.0", asset))

    p1 = _make_plugin(keypair, base)
    p1.on_startup(SimpleNamespace(base_dir=tmp_path))
    try:
        assert p1.check()["state"] == "available"
        skipped = p1.skip_version()
        assert skipped["state"] == "idle" and skipped["skippedVersion"] == "1.1.0"
        assert p1.check(user_initiated=False)["state"] == "up-to-date"
        assert p1.check(user_initiated=True)["state"] == "available"
        auto = p1.set_automatic_checks(True)
        assert auto["automaticChecks"] is True
    finally:
        p1.on_shutdown()

    # New plugin instance loads persisted preferences.
    p2 = _make_plugin(keypair, base)
    p2.on_startup(SimpleNamespace(base_dir=tmp_path))
    try:
        assert p2.info()["automaticChecks"] is True
        assert p2.info()["skippedVersion"] == "1.1.0"
        assert p2.check(user_initiated=False)["state"] == "up-to-date"
        _publish_root(local_http, asset, _sign_feed(keypair, "1.2.0", asset))
        assert p2.check(user_initiated=False)["state"] == "available"
    finally:
        p2.on_shutdown()


def test_background_auto_check_disabled_in_dev_session(keypair, monkeypatch, tmp_path):
    monkeypatch.setenv("PYWING_UPDATER_DATA_DIR", str(tmp_path / "st"))
    monkeypatch.setenv("PYWING_DEV", "1")
    plugin = _make_plugin(keypair, "https://example.com/feed", auto_check=True)
    plugin.on_startup(SimpleNamespace(base_dir=tmp_path))
    try:
        assert plugin._timer is None
        assert plugin.info()["automaticChecks"] is True  # preference stored, dev suppresses run
    finally:
        plugin.on_shutdown()


def test_download_verifies_hash_and_caches_asset(local_http, keypair, env_ready, tmp_path):
    asset = b"A" * 700_000
    feed = _sign_feed(keypair, "1.1.0", asset)
    _publish_root(local_http, asset, feed)
    plugin = _make_plugin(keypair, base_url_root(local_http))
    try:
        assert plugin.check()["state"] == "available"
        res = plugin.download(version="1.1.0")
        assert res["state"] == "downloaded" and res["progress"] == 1.0
        path = plugin._downloaded_file
        assert path is not None and sha256_file(path)[0] == feed["sha256"]
        assert not list(path.parent.glob("*.part"))

        # Second download hits verified cache without re-fetching asset bytes.
        _base, state = local_http
        before_hits = state.hits.get("/demo-setup.exe", 0)
        res2 = plugin.download()
        assert res2["state"] == "downloaded"
        assert state.hits.get("/demo-setup.exe", 0) == before_hits

        # Wrong version argument rejected.
        bad_ver = plugin.download(version="9.9.9")
        assert bad_ver["state"] == "error"
    finally:
        plugin.on_shutdown()


def test_download_integrity_failure_cleans_partial(local_http, keypair, env_ready, tmp_path):
    good_asset = b"B" * 300_000
    feed = _sign_feed(keypair, "1.1.0", good_asset)
    _publish_root(local_http, b"C" * 300_000, feed)  # wrong content served
    plugin = _make_plugin(keypair, base_url_root(local_http))
    try:
        plugin.check()
        res = plugin.download()
        assert res["state"] == "error"
        assert "SHA-256" in res["error"] or "size" in res["error"]
        dl_dir = plugin._data_root() / "downloads"
        files = list(dl_dir.rglob("*")) if dl_dir.exists() else []
        assert all(not p.name.endswith(".part") for p in files)
        assert plugin._downloaded_file is None
    finally:
        plugin.on_shutdown()


def test_download_cancellation_stops_stream(local_http, keypair, env_ready, tmp_path):
    big = b"D" * (3 * 1024 * 1024)
    feed = _sign_feed(keypair, "1.1.0", big, asset_url="slow.exe")
    _base, state = local_http
    plat, arch = update_platform_tokens()
    state.files["/slow.exe"] = big
    state.files[f"/update-{plat}-{arch}.json"] = json.dumps(feed).encode("utf-8")
    state.slow_started = threading.Event()
    state.slow_chunks = 400

    plugin = _make_plugin(keypair, base_url_root(local_http))
    try:
        assert plugin.check()["state"] == "available"
        holder = {}

        def run_dl():
            holder["result"] = plugin.download()

        t = threading.Thread(target=run_dl)
        t.start()
        assert state.slow_started.wait(timeout=5)
        deadline = time.time() + 3
        while time.time() < deadline and plugin.info()["state"] != "downloading":
            time.sleep(0.01)
        cancelled = plugin.cancel_download()
        assert cancelled is True
        t.join(timeout=8)
        assert not t.is_alive()
        assert holder["result"]["state"] == "cancelled"
        assert plugin.cancel_download() is False
        assert not list((plugin._data_root()).rglob("*.part"))
    finally:
        plugin.on_shutdown()


def test_install_integrity_recheck_and_launcher_invocation(local_http, keypair, env_ready, tmp_path, monkeypatch):
    asset = b"installable" * 100
    feed = _sign_feed(keypair, "1.1.0", asset)
    _publish_root(local_http, asset, feed)
    plugin = _make_plugin(keypair, base_url_root(local_http))
    launcher = tmp_path / "bundle" / "demo.exe"
    launcher.parent.mkdir(parents=True)
    launcher.write_bytes(b"old launcher")
    launch_spy = MagicMock()
    quit_spy = MagicMock()
    monkeypatch.setattr(plugin, "_can_install", lambda: True)
    monkeypatch.setattr(plugin, "_installed_launcher_path", lambda: launcher)
    monkeypatch.setattr(plugin, "_launch_inno_update", launch_spy)
    monkeypatch.setattr(plugin, "_schedule_app_quit", quit_spy)
    try:
        assert plugin.install()["state"] == "error"
        plugin.check()
        assert plugin.download()["state"] == "downloaded"
        res = plugin.install(version="1.1.0")
        assert res["state"] == "installing"
        launch_spy.assert_called_once()
        quit_spy.assert_called_once()

        # Simulate installer having failed before app quit by resetting busy and tampering file.
        plugin._end_busy()
        plugin._downloaded_file.write_bytes(b"tampered on disk")
        launch_spy.reset_mock()
        tampered = plugin.install()
        assert tampered["state"] == "error"
        assert "integrity" in tampered["error"]
        launch_spy.assert_not_called()
    finally:
        plugin.on_shutdown()


def test_inno_helper_powershell_script_encoding(tmp_path, keypair, monkeypatch):
    import pywing.plugins.updater as mod

    monkeypatch.setattr(mod, "sys", SimpleNamespace(platform="win32"))
    work = tmp_path / "O'Brien dir"
    work.mkdir()
    installer = work / "demo-setup.exe"
    launcher = work / "installed" / "demo.exe"
    popen_spy = MagicMock()
    monkeypatch.setattr(mod.subprocess, "Popen", popen_spy)
    monkeypatch.setattr(mod.shutil, "which", lambda name: r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
    monkeypatch.setattr(mod.os, "getpid", lambda: 4242)

    plugin = _make_plugin(keypair, "https://example.com/feed")
    plugin._launch_inno_update(installer, launcher)

    argv = popen_spy.call_args.args[0]
    idx = argv.index("-EncodedCommand")
    script = base64.b64decode(argv[idx + 1]).decode("utf-16-le")
    assert "$appPid = 4242" in script
    assert "Wait-Process -Id $appPid -Timeout 60" in script
    assert "/VERYSILENT" in script and "/CLOSEAPPLICATIONS" in script and "/NORESTART" in script
    assert "O''Brien dir" in script  # single quotes escaped for PowerShell
    assert "Start-Process -FilePath" in script and "$code -eq 0 -or $code -eq 3010" in script
    assert popen_spy.call_args.kwargs["close_fds"] is True


def test_default_updater_window_route_and_security(tmp_path):
    app_dist = tmp_path / "dist"
    app_dist.mkdir()
    index = map_pywing_uri(f"{UPDATER_WINDOW_URL}", app_dist)
    assert index is not None and index.is_file()
    assert "pywing" in str(index) and "assets" in str(index)
    css = map_pywing_uri(UPDATER_WINDOW_URL.replace("index.html", "updater.css"), app_dist)
    js = map_pywing_uri(UPDATER_WINDOW_URL.replace("index.html", "updater.js"), app_dist)
    assert css and css.is_file() and js and js.is_file()
    assert map_pywing_uri(UPDATER_WINDOW_URL.replace("/index.html", "/"), app_dist) == index or map_pywing_uri("pywing://localhost/__pywing_updater__/", app_dist) == index

    # Traversal and unknown files inside reserved prefix are denied.
    assert map_pywing_uri("pywing://localhost/__pywing_updater__/../bridge.js", app_dist) is None
    assert map_pywing_uri("pywing://localhost/__pywing_updater__/%2e%2e/bridge.js", app_dist) is None
    assert map_pywing_uri("pywing://localhost/__pywing_updater__/evil.js", app_dist) is None
    assert map_pywing_uri(f"pywing://evil{UPDATER_WINDOW_URL.split('pywing://localhost', 1)[1]}", app_dist) is None
    # Normal app routes still use app asset_root.
    (app_dist / "app.js").write_text("1", encoding="utf-8")
    assert map_pywing_uri("pywing://localhost/app.js", app_dist) == (app_dist / "app.js").resolve()

    html = index.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html
    assert "script-src 'self'" in html and "connect-src 'none'" in html
    assert "<script>" not in html  # no inline scripts
    js_text = js.read_text(encoding="utf-8")
    assert ".textContent" in js_text and "style.cssText" not in js_text
    assert "eval(" not in js_text and "innerHTML" not in js_text


def test_open_update_window_creates_focuses_reopens(keypair, monkeypatch):
    ctrl = MagicMock()
    ctrl.open.side_effect = [55, 66]
    ctrl.get_info.return_value = {"id": 55}
    install_window_controller(ctrl)
    fake_native_ctrl = MagicMock()
    fake_native_ctrl.native_view.return_value = MagicMock()
    native_cls = MagicMock(return_value=fake_native_ctrl)
    monkeypatch.setattr("pywing.plugins.updater_native.UpdaterNativeController", native_cls)
    monkeypatch.setattr("pywing.plugins.updater.UpdaterPlugin._use_native_window", lambda self: True)
    try:
        plugin = _make_plugin(keypair, "https://example.com/feed")
        wid = plugin.open_window(auto_check=True)
        assert wid == 55
        kwargs = ctrl.open.call_args.kwargs
        assert kwargs["label"] == "pywing-updater"
        assert kwargs.get("url") is None
        assert kwargs["width"] == 496
        assert kwargs["height"] == 187
        assert kwargs["content"] is fake_native_ctrl.native_view.return_value
        fake_native_ctrl.start_boot.assert_called_with(auto_check=True)

        # Already open -> focus existing.
        assert plugin.open_window(auto_check=False) == 55
        ctrl.focus.assert_called_with(window=55)
        assert ctrl.open.call_count == 1

        # Window was closed -> reopen fresh.
        ctrl.get_info.side_effect = WindowNotFoundError("gone")
        assert plugin.open_window(auto_check=False) == 66
        assert ctrl.open.call_count == 2
    finally:
        reset_window_controller()


def test_error_operation_and_localized_strings_and_download_prefs(keypair, tmp_path, monkeypatch):
    from pywing.plugins.updater import resolve_language, strings_for

    monkeypatch.setenv("PYWING_UPDATER_DATA_DIR", str(tmp_path / "prefs-st"))
    plugin = updater(
        public_key=keypair[1], url="https://example.com/feed", version="1.0.0", language="zh-CN"
    )
    assert resolve_language("auto") in {"en", "zh-CN"}
    assert resolve_language("zh_CN") == "zh-CN" and resolve_language("en") == "en"
    assert strings_for("zh-CN")["skip"] == "跳过这个版本"
    assert strings_for("zh-CN")["install"] == "安装更新"
    assert plugin.info()["strings"]["skip"] == "跳过这个版本"

    # Download before any check -> download operation error with error message.
    dl = plugin.download()
    assert dl["state"] == "error" and dl["operation"] == "download"
    ins = plugin.install()
    assert ins["state"] == "error" and ins["operation"] == "install"
    assert strings_for("zh-CN")["install_error"] and strings_for("zh-CN")["check_error"]

    auto_dl = plugin.set_automatic_downloads(False)
    assert auto_dl["automaticDownloads"] is False
    p2 = updater(public_key=keypair[1], url="https://example.com/feed", version="1.0.0", language="zh-CN")
    assert p2.info()["automaticDownloads"] is False


def test_bracketed_changelog_heading(tmp_path):
    from pywing.fastbuild.update_feed import extract_changelog_notes

    (tmp_path / "CHANGELOG.md").write_text(
        "## [1.2.0] - 2026-12-25\n\n- Fixed thing\n\n## [1.1.0]\n- Old\n",
        encoding="utf-8",
    )
    assert extract_changelog_notes(tmp_path, "1.2.0") == "- Fixed thing"


def test_changelog_notes_signed_and_tamper_evident(tmp_path, keypair):
    from pywing.fastbuild.update_feed import extract_changelog_notes

    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## Unreleased\n\n- next\n\n## 1.4.0\n\n- Fixed crash\n- Faster startup\n\n## 1.3.0\n- Older\n",
        encoding="utf-8",
    )
    notes = extract_changelog_notes(tmp_path, "1.4.0")
    assert "Fixed crash" in notes and "Older" not in notes and "Unreleased" not in notes
    assert extract_changelog_notes(tmp_path, "9.9.9") == ""

    asset = b"abc"
    feed = _sign_feed(keypair, "1.4.0", asset, notes=notes)
    verify_manifest(feed, keypair[1])
    feed["notes"] = "forged notes"
    with pytest.raises(UpdateManifestError):
        verify_manifest(feed, keypair[1])
