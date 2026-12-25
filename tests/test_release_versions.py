from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts" / "check_release_versions.py"
_SPEC = importlib.util.spec_from_file_location("pywing_release_versions", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
release_versions = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(release_versions)


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _write_version_tree(root: Path, python: str, npm: str) -> None:
    (root / "pyproject.toml").write_text(
        f'[project]\nversion = "{python}"\n', encoding="utf-8"
    )
    (root / "src/pywing").mkdir(parents=True)
    (root / "src/pywing/__init__.py").write_text(
        f'__version__ = "{python}"\n', encoding="utf-8"
    )
    (root / "uv.lock").write_text(
        f'[[package]]\nname = "pywing"\nversion = "{python}"\n'
        'source = { editable = "." }\n',
        encoding="utf-8",
    )
    _write_json(root / "packages/api/package.json", {"version": npm})
    _write_json(
        root / "packages/api/package-lock.json",
        {"version": npm, "packages": {"": {"version": npm}}},
    )
    (root / "packages/api/src").mkdir(parents=True)
    (root / "packages/api/src/version.ts").write_text(
        f'export const PYWING_API_VERSION = "{npm}";\n', encoding="utf-8"
    )
    _write_json(
        root / "src/pywing/templates/app/package.json",
        {"dependencies": {"@pywing/api": npm}},
    )


def test_repository_release_versions_match() -> None:
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    expected = pyproject["project"]["version"]
    assert release_versions.check_versions() == (expected, expected)


@pytest.mark.parametrize(
    ("value", "normalized"),
    [
        ("0.1.0", "0.1.0"),
        ("0.1.0rc1", "0.1.0-rc.1"),
        ("0.1.0-rc.1", "0.1.0-rc.1"),
        ("0.1.0a2", "0.1.0-a.2"),
        ("0.1.0-beta.3", "0.1.0-b.3"),
    ],
)
def test_normalize_release_versions(value: str, normalized: str) -> None:
    assert release_versions.normalize_version(value) == normalized


def test_version_checker_rejects_scaffold_mismatch(tmp_path: Path) -> None:
    _write_version_tree(tmp_path, "0.1.0rc1", "0.1.0-rc.1")
    _write_json(
        tmp_path / "src/pywing/templates/app/package.json",
        {"dependencies": {"@pywing/api": "^0.0.6"}},
    )
    with pytest.raises(ValueError, match="app template"):
        release_versions.check_versions(tmp_path)


def test_version_checker_rejects_lockstep_mismatch(tmp_path: Path) -> None:
    _write_version_tree(tmp_path, "0.1.0rc2", "0.1.0-rc.1")
    with pytest.raises(ValueError, match="after normalization"):
        release_versions.check_versions(tmp_path)
