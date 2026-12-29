from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pywing.doctor import _build_checks, _fastbuild_check
from pywing.project import ConfigError, load_project


def test_native_ui_config_skips_frontend_requirements(tmp_path: Path) -> None:
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "native"\nui = "native"\n',
        encoding="utf-8",
    )
    project = load_project(tmp_path, require_entry=False)
    assert project.is_native_ui
    assert project.ui == "native"
    assert not project.uses_dev_server
    assert project.assets_ready
    assert project.url == "about:blank"

    checks = _build_checks(project, _fastbuild_check())
    frontend = next(item for item in checks if item.id == "build-frontend")
    assert frontend.status == "ok"
    assert "not required" in frontend.detail


def test_native_examples_are_marked_native_ui() -> None:
    for name in ("native-counter", "native-greeting", "native-gallery", "native-showcase"):
        project = load_project(Path("examples") / name)
        assert project.is_native_ui
        assert not project.uses_dev_server


def test_ui_mode_rejects_unknown_value(tmp_path: Path) -> None:
    (tmp_path / "pywing.toml").write_text(
        '[app]\nui = "native-ish"\n', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=r"\[app\]\.ui"):
        load_project(tmp_path, require_entry=False)


def test_macos_native_project_checks_metal_dylib(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "native"\nui = "native"\n', encoding="utf-8"
    )
    project = load_project(tmp_path, require_entry=False)
    monkeypatch.setattr("sys.platform", "darwin")

    original_is_file = Path.is_file
    state = {"present": True}

    def fake_is_file(self: Path) -> bool:
        if self.name == "pywing_native.dylib":
            return state["present"]
        return original_is_file(self)

    monkeypatch.setattr(Path, "is_file", fake_is_file)
    native_check = next(
        item for item in _build_checks(project, _fastbuild_check()) if item.id == "build-native"
    )
    assert native_check.status == "ok"
    assert "Metal" in native_check.name

    state["present"] = False
    native_check = next(
        item for item in _build_checks(project, _fastbuild_check()) if item.id == "build-native"
    )
    assert native_check.status == "fail"
    assert "scripts/build_native.sh" in (native_check.fix or "")


def test_macos_native_bundle_excludes_webkit_pyobjc_binding(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import sys
    from types import SimpleNamespace

    from pywing.fastbuild.deps import DependencyResolver

    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "native"\nui = "native"\n', encoding="utf-8"
    )
    native_project = load_project(tmp_path, require_entry=False)

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "pywing.toml").write_text(
        '[app]\nname = "web"\n', encoding="utf-8"
    )
    web_project = load_project(tmp_path / "web", require_entry=False)

    def allowed_for(project, platform: str) -> set[str]:
        monkeypatch.setattr(sys, "platform", platform)
        resolver = object.__new__(DependencyResolver)
        resolver.project = project
        dist = SimpleNamespace(requires=[
            "packaging>=24",
            "pyobjc-framework-Cocoa>=10.0; sys_platform == 'darwin'",
            "pyobjc-framework-WebKit>=10.0; sys_platform == 'darwin'",
        ])
        resolver.index = SimpleNamespace(by_name={"pywing": dist})
        seen: list[str] = []
        resolver.add_requirement = lambda req, reason: seen.append(req.name)
        resolver._warn = lambda message: None
        resolver._add_pywing_requirements()
        return {name.lower() for name in seen}

    native_allowed = allowed_for(native_project, "darwin")
    assert "packaging" in native_allowed
    assert "pyobjc-framework-cocoa" in native_allowed
    assert "pyobjc-framework-webkit" not in native_allowed
    assert "pyobjc-framework-webkit" in allowed_for(web_project, "darwin")


@pytest.mark.skipif(sys.platform != "darwin", reason="requires macOS pyobjc")
def test_mac_host_import_does_not_load_webkit_until_webview_used() -> None:
    import subprocess
    import sys

    code = (
        "import sys; "
        "from pywing.platforms.mac.host import MacHost; "
        "assert 'WebKit' not in sys.modules, sorted(m for m in sys.modules if m.startswith('WebKit')); "
        "from pywing.platforms.mac.host import NavigationDelegate; "
        "assert NavigationDelegate is not None; "
        "assert 'WebKit' in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)
