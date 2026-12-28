from __future__ import annotations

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
    for name in ("native-counter", "native-greeting"):
        project = load_project(Path("examples") / name)
        assert project.is_native_ui
        assert not project.uses_dev_server


def test_ui_mode_rejects_unknown_value(tmp_path: Path) -> None:
    (tmp_path / "pywing.toml").write_text(
        '[app]\nui = "native-ish"\n', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match=r"\[app\]\.ui"):
        load_project(tmp_path, require_entry=False)
