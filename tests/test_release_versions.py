from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts" / "check_release_versions.py"
_SPEC = importlib.util.spec_from_file_location("pywing_release_versions", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
release_versions = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(release_versions)


def _write_version_tree(root: Path, python: str) -> None:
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


def test_repository_release_versions_match() -> None:
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    expected = pyproject["project"]["version"]
    assert release_versions.check_versions() == expected


def test_version_checker_rejects_init_mismatch(tmp_path: Path) -> None:
    _write_version_tree(tmp_path, "0.2.0")
    (tmp_path / "src/pywing/__init__.py").write_text(
        '__version__ = "0.1.0"\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="__init__.py"):
        release_versions.check_versions(tmp_path)


def test_version_checker_rejects_uv_lock_mismatch(tmp_path: Path) -> None:
    _write_version_tree(tmp_path, "0.2.0")
    (tmp_path / "uv.lock").write_text(
        '[[package]]\nname = "pywing"\nversion = "0.1.9"\nsource = { editable = "." }\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="uv.lock"):
        release_versions.check_versions(tmp_path)
