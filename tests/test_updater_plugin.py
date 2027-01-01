from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pywing.plugins.config import (
    BUILTIN_PLUGINS,
    load_configured_plugins,
    plugin_build_requirements,
    plugin_import_targets,
)
from pywing.plugins.updater import (
    INFO_FILENAME,
    PRIVATE_KEY_ENV,
    PRIVATE_KEY_FILE_ENV,
    UpdaterPlugin,
    updater,
    updater_options_from_config,
)
from pywing.update_manifest import generate_keypair, verify_manifest


@pytest.fixture
def keypair() -> tuple[str, str]:
    return generate_keypair()


def _options(keypair, **overrides):
    priv, pub = keypair
    del priv
    base = {
        "public_key": pub,
        "url": "https://example.com/releases/latest/download/",
        "version": "1.2.3",
    }
    base.update(overrides)
    return base


def test_builtin_updater_registration_and_plugin_config(keypair) -> None:
    assert BUILTIN_PLUGINS["updater"] == ("pywing.plugins.updater", "updater")
    config = {"updater": _options(keypair)}
    assert plugin_import_targets(config) == ["pywing.plugins.updater"]
    loaded = load_configured_plugins(config)
    assert len(loaded) == 1 and isinstance(loaded[0], UpdaterPlugin)
    assert loaded[0].name == "updater"
    for method in (
        "info",
        "check",
        "download",
        "cancel_download",
        "install",
        "skip_version",
        "set_automatic_checks",
        "set_automatic_downloads",
        "open_window",
    ):
        assert callable(getattr(loaded[0], method))

    assert updater_options_from_config({"updater": False}) is None
    assert updater_options_from_config({"updater": {"enabled": False}}) is None
    assert updater_options_from_config({"updater": {"factory": "x:y"}}) is None
    assert updater_options_from_config(config) == config["updater"]


def test_updater_plugin_validation(keypair) -> None:
    with pytest.raises(ValueError, match="pyw update-keygen"):
        updater(public_key="not-a-key", url="https://example.com/feed/")
    with pytest.raises(ValueError, match="https"):
        updater(public_key=keypair[1], url="http://example.com/feed")
    with pytest.raises(ValueError, match="channel"):
        updater(**_options(keypair, channel="bad channel!"))
    with pytest.raises(ValueError):
        updater(**_options(keypair, version="not-a-version"))


def test_plugin_build_requirements_only_for_enabled_builtin_updater(keypair) -> None:
    assert plugin_build_requirements({}) == []
    assert plugin_build_requirements({"updater": False}) == []
    assert plugin_build_requirements({"updater": {"enabled": False}}) == []
    assert plugin_build_requirements({"updater": {"factory": "custom:make"}}) == []
    assert plugin_build_requirements({"updater": True}) == ["cryptography>=43"]
    assert plugin_build_requirements({"updater": _options(keypair)}) == [
        "cryptography>=43"
    ]

    # Planner injects requirement through normal resolver dependency expansion.
    from pywing.fastbuild.deps import DependencyResolver

    resolver = object.__new__(DependencyResolver)
    resolver.project = SimpleNamespace(plugins={"updater": _options(keypair)})
    resolver.add_requirement = MagicMock()
    resolver._add_plugin_build_requirements()
    assert resolver.add_requirement.call_count == 1
    req = resolver.add_requirement.call_args.args[0]
    assert req.name == "cryptography"


def test_updater_plugin_dependency_included_only_when_enabled(keypair, tmp_path: Path) -> None:
    from pywing.fastbuild import deps
    from pywing.project import load_project

    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text(
        "from pywing import App\n", encoding="utf-8"
    )
    (tmp_path / "pywing.toml").write_text(
        f'[app]\nname = "demo"\n[plugins.updater]\n'
        f'public_key = "{keypair[1]}"\nurl = "https://example.com/feed"\n'
        'version = "1.0.0"\n',
        encoding="utf-8",
    )
    project = load_project(tmp_path)
    plan = deps.resolve_dependencies(project)
    names = {p.name for p in plan.packages}
    assert "cryptography" in names
    assert "packaging" in names


def test_updater_plugin_info_via_direct_python_call(keypair, tmp_path: Path) -> None:
    plugin = updater(**_options(keypair))
    plugin.on_startup(SimpleNamespace(base_dir=tmp_path, services=None))
    info = plugin.info()
    assert info["plugin"] == "updater"
    assert info["version"] == "1.2.3"
    assert info["channel"] == "stable"
    assert info["public_key"] == keypair[1]


def test_updater_open_window_unsupported_platform(keypair, tmp_path: Path, monkeypatch) -> None:
    plugin = updater(**_options(keypair))
    plugin.on_startup(SimpleNamespace(base_dir=tmp_path, services=None))
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(RuntimeError, match="updater window is only supported on Windows and macOS"):
        plugin.open_window()


def test_updater_version_from_pyproject_or_bundle_info(keypair, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "2.0.0"\n', encoding="utf-8")
    plugin = updater(public_key=keypair[1], url="https://example.com/feed")
    ctx = SimpleNamespace(base_dir=tmp_path)
    plugin.on_startup(ctx)
    assert plugin.info()["version"] == "2.0.0"

    other_dir = tmp_path / "bundle-app"
    other_dir.mkdir()
    (other_dir / INFO_FILENAME).write_text(
        json.dumps({"version": "3.1.0", "app_id": "com.pywing.demo"}),
        encoding="utf-8",
    )
    bundled_plugin = updater(public_key=keypair[1], url="https://example.com/feed")
    ctx2 = SimpleNamespace(base_dir=other_dir)
    bundled_plugin.on_startup(ctx2)
    assert bundled_plugin.info()["version"] == "3.1.0"
    assert bundled_plugin.info()["app_id"] == "com.pywing.demo"


def test_plugin_import_does_not_load_other_plugins() -> None:
    import subprocess

    code = (
        "import sys; import pywing.plugins.updater; "
        "print('\\n'.join(sorted(m for m in sys.modules if m.startswith('pywing.plugins.'))))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert "pywing.plugins.updater" in out
    assert "pywing.plugins.dialogs" not in out


def test_write_update_feed_and_runtime_info(tmp_path: Path, keypair) -> None:
    from pywing.fastbuild.update_feed import (
        write_update_feed,
        write_update_runtime_info,
    )
    from pywing.plugins.updater import REQUIRE_KEY_ENV
    from pywing.project import load_project

    priv, pub = keypair
    project_root = tmp_path / "app"
    (project_root / "src-pywing").mkdir(parents=True)
    (project_root / "src-pywing" / "main.py").write_text("# entry\n", encoding="utf-8")
    (project_root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "1.2.3"\n', encoding="utf-8"
    )
    (project_root / "pywing.toml").write_text(
        f"""
[app]
name = "demo"

[build]
bundle = "installer"

[plugins.updater]
url = "https://github.com/me/demo/releases/latest/download/"
public_key = "{pub}"
""",
        encoding="utf-8",
    )
    project = load_project(project_root)
    app_dir = project.output_dir / "demo-fast" / "app"
    app_dir.mkdir(parents=True)
    (app_dir / "pywing.toml").write_text(
        (project_root / "pywing.toml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    installer = project.output_dir / "demo-setup.exe"
    project.output_dir.mkdir(parents=True, exist_ok=True)
    installer.write_bytes(b"fake-installer-payload")

    info_path = write_update_runtime_info(
        project, app_dir, platform_token="windows", arch_token="x64"
    )
    assert info_path == app_dir / INFO_FILENAME
    info = json.loads(info_path.read_text(encoding="utf-8"))
    assert info["version"] == "1.2.3"

    # No private key -> local bundle build skips signed manifest cleanly.
    skipped = write_update_feed(
        project,
        installer,
        bundle_format="installer",
        platform_token="windows",
        arch_token="x64",
        env={},
    )
    assert skipped is None

    # require key flag turns missing key into a build failure.
    with pytest.raises(RuntimeError, match=PRIVATE_KEY_ENV):
        write_update_feed(
            project,
            installer,
            bundle_format="installer",
            platform_token="windows",
            arch_token="x64",
            env={REQUIRE_KEY_ENV: "1"},
        )

    feed_path = write_update_feed(
        project,
        installer,
        bundle_format="installer",
        platform_token="windows",
        arch_token="x64",
        env={PRIVATE_KEY_ENV: priv},
    )
    assert feed_path == project.output_dir / "update-windows-x64.json"
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    verified = verify_manifest(
        feed,
        pub,
        expected_app_id="com.pywing.demo",
        expected_channel="stable",
        expected_platform="windows",
        expected_arch="x64",
    )
    assert verified["version"] == "1.2.3"
    assert verified["kind"] == "inno-installer"
    assert verified["url"] == "demo-setup.exe"
    assert verified["size"] == installer.stat().st_size
    assert verified["sha256"] == sha256_hex(installer.read_bytes())

    # File-based key path works too, and wrong key pair is rejected.
    key_file = tmp_path / "signing.key"
    key_file.write_text(priv + "\n", encoding="utf-8")
    feed_from_file = write_update_feed(
        project,
        installer,
        bundle_format="installer",
        platform_token="windows",
        arch_token="x64",
        env={PRIVATE_KEY_FILE_ENV: str(key_file)},
    )
    assert feed_from_file == feed_path
    verify_manifest(feed_from_file and json.loads(feed_from_file.read_text()), pub)

    _p2, pub2 = generate_keypair()
    wrong_proj = dataclasses.replace(
        project,
        plugins={
            "updater": {
                "public_key": pub2,
                "url": "https://example.com/feed/",
            }
        },
    )
    with pytest.raises(RuntimeError, match="does not match"):
        write_update_feed(
            wrong_proj,
            installer,
            bundle_format="installer",
            platform_token="windows",
            arch_token="x64",
            env={PRIVATE_KEY_ENV: priv},
        )

    # Non-installer formats skip without reading a private key.
    assert (
        write_update_feed(
            project,
            installer,
            bundle_format="dir",
            platform_token="windows",
            arch_token="x64",
            env={},
        )
        is None
    )


def sha256_hex(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()
