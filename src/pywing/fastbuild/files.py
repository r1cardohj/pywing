"""Project file filtering and lightweight source scanning helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from pywing.project import PywingProject

EXCLUDED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".DS_Store",
}


def project_ignore(
    project_root: Path,
    output_dir: Path,
    frontend_dist: Path | None = None,
) -> Callable[[str, list[str]], set[str]]:
    output_resolved = output_dir.resolve()

    def _ignore(directory: str, names: list[str]) -> set[str]:
        directory_path = Path(directory).resolve()
        ignored: set[str] = set()
        for name in names:
            path = directory_path / name
            if name in EXCLUDED_DIRS:
                ignored.add(name)
            elif name.endswith((".pyc", ".pyo")):
                ignored.add(name)
            elif path.resolve() == output_resolved:
                ignored.add(name)
        return ignored

    return _ignore


def iter_project_python_files(project: PywingProject):
    ignore = project_ignore(project.root, project.output_dir, project.frontend_dist)
    for dirpath, dirnames, filenames in os.walk(project.root):
        ignored = ignore(dirpath, list(dirnames) + list(filenames))
        dirnames[:] = sorted(name for name in dirnames if name not in ignored)
        for filename in sorted(filenames):
            if filename in ignored:
                continue
            if filename.endswith(".py"):
                yield Path(dirpath) / filename


def _contains_python(directory: Path, output_resolved: Path) -> bool:
    for dirpath, dirnames, filenames in os.walk(directory):
        path = Path(dirpath)
        if path.resolve() == output_resolved:
            dirnames[:] = []
            continue
        dirnames[:] = [name for name in dirnames if name not in EXCLUDED_DIRS]
        if any(name.endswith(".py") for name in filenames):
            return True
    return False


def local_top_level_names(project: PywingProject) -> set[str]:
    """Top-level modules/packages provided by the copied project tree."""
    names = {"pywing"}
    output_resolved = project.output_dir.resolve()

    def _scan(directory: Path) -> None:
        if not directory.is_dir():
            return
        try:
            children = sorted(directory.iterdir(), key=lambda item: item.name)
        except OSError:
            return
        for child in children:
            if child.name in EXCLUDED_DIRS:
                continue
            try:
                resolved = child.resolve()
            except OSError:
                continue
            if resolved == output_resolved:
                continue
            if child.is_file() and child.suffix == ".py":
                names.add(child.stem)
            elif child.is_dir() and _contains_python(child, output_resolved):
                names.add(child.name)

    _scan(project.root)
    _scan(project.entry.parent)
    return names
