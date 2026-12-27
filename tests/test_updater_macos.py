from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pywing.plugins.updater as updater_mod
from pywing.fastbuild.packager import create_zip
from pywing.fastbuild.update_feed import write_update_feed
from pywing.plugins.updater import (
    _MACOS_INSTALL_SCRIPT,
    PRIVATE_KEY_ENV,
    UpdaterPlugin,
    updater,
)
from pywing.project import load_project
from pywing.update_manifest import (
    MANIFEST_SCHEMA_VERSION,
    UpdateManifestError,
    generate_keypair,
    sign_manifest,
    verify_manifest,
)
from pywing.update_publish import build_publish_plan


@pytest.fixture(scope="module")
def keypair():
    return generate_keypair()


def _make_project(root: Path, public_key: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "1.2.0"\n', encoding="utf-8"
    )
    (root / "pywing.toml").write_text(
        '[app]\nname = "demo"\nbundle_id = "com.pywing.demo"\n'
        "[plugins.updater]\n"
        f'public_key = "{public_key}"\n'
        'url = "https://github.com/acme/demo/releases/latest/download/"\n',
        encoding="utf-8",
    )
    return root


def _signed_macos_manifest(
    keypair: tuple[str, str],
    *,
    version: str = "1.3.0",
    asset_name: str = "demo.zip",
    asset_bytes: bytes = b"macos-zip-bytes",
    kind: str = "macos-app-zip",
) -> dict:
    return sign_manifest(
        {
            "schema": MANIFEST_SCHEMA_VERSION,
            "app_id": "com.pywing.demo",
            "channel": "stable",
            "platform": "macos",
            "arch": "arm64",
            "version": version,
            "published_at": "2026-12-27T00:00:00Z",
            "kind": kind,
            "url": asset_name,
            "size": len(asset_bytes),
            "sha256": hashlib.sha256(asset_bytes).hexdigest(),
        },
        keypair[0],
    )


def test_macos_manifest_kind_and_asset_filename(keypair):
    manifest = _signed_macos_manifest(keypair)
    verified = verify_manifest(
        manifest,
        keypair[1],
        expected_platform="macos",
        expected_arch="arm64",
    )
    assert verified["kind"] == "macos-app-zip"
    assert UpdaterPlugin._asset_filename(verified) == "demo.zip"

    bad_kind = _signed_macos_manifest(keypair, kind="dmg-image")
    with pytest.raises(UpdateManifestError):
        verify_manifest(bad_kind, keypair[1])

    wrong_ext = dict(verified, url="demo.exe")
    with pytest.raises(UpdateManifestError, match="\\.zip"):
        UpdaterPlugin._asset_filename(wrong_ext)


def test_write_update_feed_macos_zip_and_publish_plan(tmp_path, keypair):
    root = _make_project(tmp_path / "proj", keypair[1])
    project = load_project(root, require_entry=False)
    dist = project.output_dir
    dist.mkdir(parents=True, exist_ok=True)
    zip_path = dist / "demo.zip"
    zip_path.write_bytes(b"macos-app-zip-payload")

    out = write_update_feed(
        project,
        zip_path,
        bundle_format="zip",
        platform_token="macos",
        arch_token="arm64",
        env={PRIVATE_KEY_ENV: keypair[0]},
    )
    assert out == dist / "update-macos-arm64.json"
    feed = json.loads(out.read_text(encoding="utf-8"))
    verified = verify_manifest(
        feed,
        keypair[1],
        expected_app_id="com.pywing.demo",
        expected_platform="macos",
        expected_arch="arm64",
    )
    assert verified["kind"] == "macos-app-zip"
    assert verified["url"] == "demo.zip"
    assert verified["size"] == zip_path.stat().st_size

    plan = build_publish_plan(
        root,
        platform_filters=["macos/arm64"],
        env={},
        git_remote="",
    )
    assert plan.manifests == [out.resolve()]
    assert plan.assets == [zip_path.resolve()]

    # Unsupported formats clear a stale feed instead of leaving an old signature.
    stale = write_update_feed(
        project,
        zip_path,
        bundle_format="dmg",
        platform_token="macos",
        arch_token="arm64",
        env={PRIVATE_KEY_ENV: keypair[0]},
    )
    assert stale is None and not out.exists()


def _build_fake_app_layout(tmp_path: Path) -> tuple[Path, Path]:
    app = tmp_path / "Demo.app"
    resources = app / "Contents" / "Resources"
    app_bin = app / "Contents" / "MacOS"
    (resources / "app").mkdir(parents=True)
    app_bin.mkdir(parents=True)
    (resources / "launcher.conf").write_text("entry=main.py\napp=app\n", encoding="utf-8")
    (app_bin / "demo").write_text("#!/bin/sh\n", encoding="utf-8")
    (resources / "app" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleExecutable": "demo",
                "CFBundleIdentifier": "com.pywing.demo",
                "CFBundlePackageType": "APPL",
            }
        )
    )
    return app, resources / "app"


def test_macos_can_install_requires_app_bundle_and_writable_parent(
    tmp_path, keypair, monkeypatch
):
    app, base_dir = _build_fake_app_layout(tmp_path)
    monkeypatch.setattr(updater_mod, "sys", SimpleNamespace(platform="darwin"))
    plugin = updater(public_key=keypair[1], url="https://example.com/feed")
    plugin._base_dir = base_dir
    plugin._platform = "macos"
    plugin._bundle_info = {"launcher": "demo", "platform": "macos"}

    assert plugin._installed_macos_app_path() == app.resolve()
    assert plugin._can_install() is True
    assert plugin._macos_bundle_identifier(app) == "com.pywing.demo"

    # Directory builds without Contents/Resources layout are not installable.
    loose_base = tmp_path / "loose" / "app"
    loose_base.mkdir(parents=True)
    (loose_base.parent / "launcher.conf").write_text("app=app\n", encoding="utf-8")
    plugin._base_dir = loose_base
    assert plugin._can_install() is False

    # Missing launcher metadata is not installable.
    plugin._base_dir = base_dir
    plugin._bundle_info = {"platform": "macos"}
    assert plugin._can_install() is False


def test_macos_client_to_outer_includes_titlebar_height(keypair, monkeypatch):
    monkeypatch.setattr(updater_mod, "sys", SimpleNamespace(platform="darwin"))
    assert UpdaterPlugin._client_to_outer(1, 520, 224) == (520, 224 + 28)
    assert UpdaterPlugin._client_to_outer(1, 640, 480) == (640, 508)


def test_install_dispatches_macos_zip_with_bundle_id_pin(tmp_path, keypair, monkeypatch):
    monkeypatch.setenv("PYWING_UPDATER_DATA_DIR", str(tmp_path / "state"))
    app = tmp_path / "Demo.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps({"CFBundleIdentifier": "com.pywing.demo"})
    )
    payload = b"verified-zip"
    zip_path = tmp_path / "demo.zip"
    zip_path.write_bytes(payload)
    manifest = {
        "kind": "macos-app-zip",
        "app_id": "com.pywing.demo",
        "version": "1.3.0",
        "size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
    launch_spy = MagicMock()
    quit_spy = MagicMock()
    plugin = updater(
        public_key=keypair[1],
        url="https://example.com/feed",
        app_id="com.pywing.demo",
        version="1.2.0",
    )
    monkeypatch.setattr(plugin, "_installed_macos_app_path", lambda: app)
    monkeypatch.setattr(plugin, "_launch_macos_update", launch_spy)
    monkeypatch.setattr(plugin, "_schedule_app_quit", quit_spy)
    plugin._downloaded_file = zip_path
    plugin._downloaded_manifest = manifest

    res = plugin.install()
    assert res["state"] == "installing"
    launch_spy.assert_called_once_with(zip_path, app, "com.pywing.demo")
    quit_spy.assert_called_once()

    # Mismatched installed bundle id must block installation before spawning helper.
    plugin._end_busy()
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps({"CFBundleIdentifier": "com.other.app"})
    )
    launch_spy.reset_mock()
    bad = plugin.install()
    assert bad["state"] == "error" and "bundle identifier" in bad["error"]
    launch_spy.assert_not_called()


def test_launch_macos_update_spawns_detached_shell_script(tmp_path, keypair, monkeypatch):
    monkeypatch.setattr(updater_mod, "sys", SimpleNamespace(platform="darwin"))
    work_parent = tmp_path / "apps"
    work_parent.mkdir()
    target = work_parent / "Demo.app"
    target.mkdir()
    zip_path = tmp_path / "demo.zip"
    zip_path.write_bytes(b"zip")

    popen_spy = MagicMock()
    monkeypatch.setattr(updater_mod.subprocess, "Popen", popen_spy)
    plugin = updater(public_key=keypair[1], url="https://example.com/feed")
    plugin._launch_macos_update(zip_path, target, "com.pywing.demo")

    argv = popen_spy.call_args.args[0]
    assert argv[:2] == ["/bin/sh", argv[1]]
    script_path = Path(argv[1])
    assert script_path.is_file()
    assert os.access(script_path, os.X_OK)
    assert "ditto -x -k" in script_path.read_text(encoding="utf-8")
    assert argv[3] == str(zip_path) and argv[4] == str(target)
    assert popen_spy.call_args.kwargs["start_new_session"] is True
    assert popen_spy.call_args.kwargs["close_fds"] is True

    # Popen failure cleans up the temporary work directory.
    def boom(*_args, **_kwargs):
        raise OSError("spawn failed")

    monkeypatch.setattr(updater_mod.subprocess, "Popen", boom)
    with pytest.raises(OSError, match="spawn failed"):
        plugin._launch_macos_update(zip_path, target, "com.pywing.demo")
    leftovers = list(work_parent.glob(".pywing-mac-update-*"))
    assert leftovers == [script_path.parent]


# ------------------------------------------------------------------ real macOS script tests

macos_only = pytest.mark.skipif(
    sys.platform != "darwin", reason="requires macOS ditto/codesign/plutil"
)


def _make_signed_app(parent: Path, bundle_id: str, marker: str) -> Path:
    app = parent / "Demo.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleExecutable": "demo",
                "CFBundleIdentifier": bundle_id,
                "CFBundleName": "Demo",
                "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": "1.0.0",
            }
        )
    )
    exe = app / "Contents" / "MacOS" / "demo"
    exe.write_text(f"#!/bin/sh\necho {marker}\n", encoding="utf-8")
    exe.chmod(0o755)
    resource = app / "Contents" / "Resources" / "version.txt"
    resource.write_text(marker, encoding="utf-8")
    os.symlink("version.txt", app / "Contents" / "Resources" / "version-link.txt")
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(app)],
        check=True,
        capture_output=True,
    )
    return app


def _make_fake_open(tmp_path: Path) -> tuple[Path, Path]:
    script = tmp_path / "fake-open.sh"
    log = tmp_path / "open-calls.log"
    script.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$1" >> "$OPEN_LOG"\nexit "${FAKE_OPEN_EXIT:-0}"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script, log


def _run_macos_script(
    work_root: Path,
    zip_path: Path,
    target_app: Path,
    bundle_id: str,
    *,
    open_exit: int = 0,
    app_pid: int | None = None,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    work_dir = Path(
        tempfile.mkdtemp(prefix=".pywing-mac-update-test-", dir=str(work_root))
    )
    script_path = work_dir / "install-macos.sh"
    script_path.write_text(_MACOS_INSTALL_SCRIPT, encoding="utf-8")
    result_log = work_root / "install-result.log"
    install_log = work_root / "macos-install.log"
    fake_open, open_log = _make_fake_open(work_root)
    owned_proc = None
    if app_pid is None:
        owned_proc = subprocess.Popen(["true"])
        owned_proc.wait()
        app_pid = owned_proc.pid
    env = dict(
        os.environ,
        PYWING_UPDATE_OPEN_BIN=str(fake_open),
        OPEN_LOG=str(open_log),
        FAKE_OPEN_EXIT=str(open_exit),
    )
    if extra_env:
        env.update(extra_env)
    try:
        completed = subprocess.run(
            [
                "/bin/sh",
                str(script_path),
                str(app_pid),
                str(zip_path),
                str(target_app),
                str(work_dir),
                bundle_id,
                str(result_log),
                str(install_log),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    return SimpleNamespace(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        result_text=(
            result_log.read_text(encoding="utf-8") if result_log.is_file() else ""
        ),
        work_dir=work_dir,
        open_log=open_log.read_text(encoding="utf-8") if open_log.is_file() else "",
    )


@macos_only
def test_macos_helper_script_swaps_signed_app_atomically(tmp_path):
    work_root = tmp_path / "O'Brien Apps"
    work_root.mkdir()
    installed_dir = work_root / "installed"
    incoming_dir = work_root / "incoming"
    installed_dir.mkdir()
    incoming_dir.mkdir()
    target_app = _make_signed_app(installed_dir, "com.pywing.demo", "OLD-1.0")
    new_app = _make_signed_app(incoming_dir, "com.pywing.demo", "NEW-1.1")
    zip_path = tmp_path / "demo.zip"
    create_zip(new_app, zip_path)

    res = _run_macos_script(work_root, zip_path, target_app, "com.pywing.demo")
    assert res.returncode == 0, res.stderr + res.stdout
    assert res.result_text == "0\n"
    assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "NEW-1.1"
    assert (target_app / "Contents" / "Resources" / "version-link.txt").is_symlink()
    assert str(target_app) in res.open_log
    assert not res.work_dir.exists()
    assert list(work_root.glob(".pywing-mac-update-test-*")) == []


@macos_only
def test_macos_helper_script_treats_zombie_child_as_exited_and_times_out_live_process(tmp_path):
    import time

    work_root = tmp_path / "zombie-check"
    work_root.mkdir()
    target_app = _make_signed_app(work_root, "com.pywing.demo", "OLD-1.0")
    new_app = _make_signed_app(tmp_path / "z-new", "com.pywing.demo", "NEW-1.1")
    zip_path = tmp_path / "z-demo.zip"
    create_zip(new_app, zip_path)

    # posix_spawn child exits immediately and is NOT tracked by subprocess.Popen
    # cleanup, so it stays a real zombie until os.waitpid in finally.
    child_pid = os.posix_spawn("/usr/bin/true", ["/usr/bin/true"], os.environ)
    try:
        time.sleep(0.3)
        stat_out = subprocess.check_output(["ps", "-o", "stat=", "-p", str(child_pid)], text=True)
        assert "Z" in stat_out
        res = _run_macos_script(
            work_root,
            zip_path,
            target_app,
            "com.pywing.demo",
            app_pid=child_pid,
            extra_env={"PYWING_UPDATE_WAIT_TICKS": "30"},
        )
        stat_after = subprocess.check_output(["ps", "-o", "stat=", "-p", str(child_pid)], text=True)
        assert "Z" in stat_after  # helper really observed a zombie PID
        assert res.returncode == 0
        assert res.result_text == "0\n"
        assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "NEW-1.1"
    finally:
        os.waitpid(child_pid, 0)

    # A genuinely live process still triggers app-still-running without touching target.
    live_child = subprocess.Popen(["sleep", "30"])
    try:
        res2 = _run_macos_script(
            work_root,
            zip_path,
            target_app,
            "com.pywing.demo",
            app_pid=live_child.pid,
            extra_env={"PYWING_UPDATE_WAIT_TICKS": "5"},
        )
        assert res2.returncode == 2
        assert res2.result_text == "app-still-running\n"
        assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "NEW-1.1"
    finally:
        live_child.kill()
        live_child.wait(timeout=5)


@macos_only
def test_macos_helper_script_restores_old_app_when_relaunch_fails(tmp_path):
    work_root = tmp_path / "rollback"
    work_root.mkdir()
    target_app = _make_signed_app(work_root, "com.pywing.demo", "OLD-1.0")
    new_app = _make_signed_app(tmp_path / "new", "com.pywing.demo", "NEW-1.1")
    zip_path = tmp_path / "demo.zip"
    create_zip(new_app, zip_path)

    res = _run_macos_script(
        work_root, zip_path, target_app, "com.pywing.demo", open_exit=1
    )
    assert res.returncode == 8
    assert res.result_text == "relaunch-failed-restored\n"
    assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "OLD-1.0"
    assert not res.work_dir.exists()


@macos_only
def test_macos_helper_script_rejects_wrong_bundle_id_and_bad_signature(tmp_path):
    work_root = tmp_path / "safety"
    work_root.mkdir()
    target_app = _make_signed_app(work_root, "com.pywing.demo", "OLD-1.0")

    other_app = _make_signed_app(tmp_path / "other", "com.other.app", "OTHER")
    wrong_zip = tmp_path / "wrong-id.zip"
    create_zip(other_app, wrong_zip)
    res = _run_macos_script(work_root, wrong_zip, target_app, "com.pywing.demo")
    assert res.returncode == 4
    assert res.result_text == "bundle-id-mismatch\n"
    assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "OLD-1.0"
    assert not res.work_dir.exists()

    # Tamper with a sealed resource after signing so codesign --verify fails.
    tampered_app = _make_signed_app(tmp_path / "tampered", "com.pywing.demo", "TAMPERED")
    with (tampered_app / "Contents" / "Resources" / "version.txt").open("a", encoding="utf-8") as fh:
        fh.write("-corrupted")
    bad_sig_zip = tmp_path / "bad-sig.zip"
    create_zip(tampered_app, bad_sig_zip)
    res2 = _run_macos_script(work_root, bad_sig_zip, target_app, "com.pywing.demo")
    assert res2.returncode == 5
    assert res2.result_text == "codesign-verification-failed\n"
    assert (target_app / "Contents" / "Resources" / "version.txt").read_text() == "OLD-1.0"
    assert not res2.work_dir.exists()
