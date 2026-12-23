"""Project file filtering and lightweight source scanning helpers."""

from __future__ import annotations

import fnmatch
import os
import shutil
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable

from pywing.project import ExtraResource, PywingProject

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

_PYWING_BUILD_ONLY_TOP_LEVEL = frozenset(
    {"cli.py", "devserver.py", "fastbuild", "templates"}
)
_PYWING_BUILD_ONLY_PLUGINS = frozenset({"package_template.py"})
_PLATFORM_PACKAGE_DIRS = frozenset({"linux", "mac", "win"})


def platform_package_dir(platform_name: str | None = None) -> str | None:
    """Return the bundled ``pywing.platforms`` subdirectory for a host."""
    value = sys.platform if platform_name is None else platform_name
    if value == "darwin":
        return "mac"
    if value == "win32":
        return "win"
    if value.startswith("linux"):
        return "linux"
    return None


def copy_pywing_runtime(
    source: Path,
    destination: Path,
    *,
    platform_name: str | None = None,
) -> None:
    """Copy only runtime pywing modules for the target platform.

    Build/dev-only modules (CLI, fastbuild, dev server, templates) and other
    platform backends are not needed inside a packaged app.
    """
    selected_platform = platform_package_dir(platform_name)
    source_resolved = source.resolve()

    def _ignore(directory: str, names: list[str]) -> set[str]:
        relative = Path(directory).resolve().relative_to(source_resolved)
        ignored = {
            name
            for name in names
            if name == "__pycache__" or name.endswith((".pyc", ".pyo"))
        }
        if relative == Path("."):
            ignored.update(
                name for name in names if name in _PYWING_BUILD_ONLY_TOP_LEVEL
            )
        elif relative == Path("plugins"):
            ignored.update(
                name for name in names if name in _PYWING_BUILD_ONLY_PLUGINS
            )
        elif relative == Path("platforms") and selected_platform is not None:
            ignored.update(
                name
                for name in names
                if name in _PLATFORM_PACKAGE_DIRS and name != selected_platform
            )
        return ignored

    shutil.copytree(source, destination, ignore=_ignore)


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


_NON_BACKEND_SCAN_DIRS = frozenset({"tests", "test"})


def iter_project_python_files(project: PywingProject):
    """Yield Python files whose third-party imports should be bundled.

    When ``[build].files`` is set, scan only files selected for the bundle so
    tests and helper scripts outside the whitelist do not pull their tooling
    (for example ``pytest``) into ``site-packages``. Without a whitelist, scan
    the project tree except ``tests/``/``test/`` directories and the frontend
    source directory (unless it contains the backend entry).
    """
    root = project.root.resolve()
    patterns = project.fast_options.files
    ignore = project_ignore(project.root, project.output_dir, project.frontend_dist)
    entry_dir = project.entry.parent.resolve()
    frontend_dir = project.frontend_dir.resolve()
    skip_frontend = (
        frontend_dir != root
        and frontend_dir != entry_dir
        and entry_dir not in frontend_dir.parents
    )
    for dirpath, dirnames, filenames in os.walk(project.root):
        ignored = ignore(dirpath, list(dirnames) + list(filenames))
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            if name in ignored:
                continue
            child = (Path(dirpath) / name).resolve()
            if patterns:
                # With a files whitelist, file_selected() below decides
                # whether each Python file is shipped and therefore scanned.
                kept_dirs.append(name)
                continue
            if name in _NON_BACKEND_SCAN_DIRS and child != entry_dir:
                continue
            if skip_frontend and child == frontend_dir:
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            if filename in ignored or not filename.endswith(".py"):
                continue
            path = Path(dirpath) / filename
            if patterns:
                try:
                    relative = path.resolve().relative_to(root).as_posix()
                except ValueError:
                    continue
                if not file_selected(relative, patterns):
                    continue
            yield path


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


def _match_components(
    path_parts: tuple[str, ...], pattern_parts: tuple[str, ...]
) -> bool:
    @lru_cache(maxsize=None)
    def _match(path_index: int, pattern_index: int) -> bool:
        if pattern_index == len(pattern_parts):
            return path_index == len(path_parts)
        pattern = pattern_parts[pattern_index]
        if pattern == "**":
            if _match(path_index, pattern_index + 1):
                return True
            return path_index < len(path_parts) and _match(
                path_index + 1, pattern_index
            )
        if path_index >= len(path_parts):
            return False
        return fnmatch.fnmatchcase(
            path_parts[path_index], pattern
        ) and _match(path_index + 1, pattern_index + 1)

    return _match(0, 0)


def match_file_pattern(relative_path: str, pattern: str) -> bool:
    """Match a project-relative POSIX path against a glob pattern.

    ``**`` crosses directory boundaries; a pattern matching a directory also
    matches everything below that directory (so ``"assets"`` includes the
    whole ``assets/`` tree).
    """
    path_parts = tuple(
        part for part in relative_path.strip("/").split("/") if part
    )
    pattern_parts = tuple(part for part in pattern.strip("/").split("/") if part)
    if not path_parts or not pattern_parts:
        return False
    for end in range(1, len(path_parts) + 1):
        if _match_components(path_parts[:end], pattern_parts):
            return True
    return False


def file_selected(relative_path: str, patterns: Iterable[str]) -> bool:
    """Apply ordered include/exclude patterns (``!pattern`` excludes)."""
    parsed: list[tuple[bool, str]] = []
    has_include = False
    for raw in patterns:
        negated = raw.startswith("!")
        pattern = raw[1:] if negated else raw
        parsed.append((negated, pattern))
        if not negated:
            has_include = True
    included = not has_include
    for negated, pattern in parsed:
        if match_file_pattern(relative_path, pattern):
            included = not negated
    return included


def copy_project_tree(
    project: PywingProject, destination: Path, patterns: Iterable[str]
) -> list[str]:
    """Copy project files selected by ``[build].files`` patterns."""
    patterns = tuple(patterns)
    destination.mkdir(parents=True, exist_ok=True)
    ignore = project_ignore(project.root, project.output_dir, project.frontend_dist)
    selected: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(project.root):
        directory = Path(dirpath)
        ignored = ignore(dirpath, list(dirnames) + list(filenames))
        dirnames[:] = sorted(name for name in dirnames if name not in ignored)
        for filename in sorted(filenames):
            if filename in ignored:
                continue
            source = directory / filename
            if source.is_symlink() and not source.exists():
                continue
            try:
                relative = source.relative_to(project.root).as_posix()
            except ValueError:
                continue
            if not file_selected(relative, patterns):
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            selected.add(relative)

    required: list[str] = []
    try:
        required.append(project.entry.relative_to(project.root).as_posix())
    except ValueError:
        pass
    if (project.root / "pywing.toml").is_file():
        required.append("pywing.toml")
    try:
        required.append(
            (project.frontend_dist / "index.html")
            .relative_to(project.root)
            .as_posix()
        )
    except ValueError:
        pass
    missing = [relative for relative in required if relative not in selected]
    if missing:
        raise RuntimeError(
            "[build].files excludes required file(s): " + ", ".join(missing)
        )
    return sorted(selected)


def _copy_extra_path(source: Path, target: Path, resources_root: Path) -> None:
    if source.is_dir():
        if target.exists() and not target.is_dir():
            relative = target.relative_to(resources_root).as_posix()
            raise RuntimeError(
                f"[build].extra_resources destination conflict: {relative}"
            )
        target.mkdir(parents=True, exist_ok=True)
        for child in sorted(source.iterdir(), key=lambda item: item.name):
            if child.name in EXCLUDED_DIRS or child.name.endswith((".pyc", ".pyo")):
                continue
            _copy_extra_path(child, target / child.name, resources_root)
        return
    if source.is_file():
        if target.exists():
            relative = target.relative_to(resources_root).as_posix()
            raise RuntimeError(
                f"[build].extra_resources destination conflict: {relative}"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return
    raise RuntimeError(
        f"[build].extra_resources source is not a file or directory: {source}"
    )


def copy_extra_resources(
    entries: Iterable[ExtraResource],
    resources_root: Path,
    *,
    project_root: Path | None = None,
    reserved_names: Iterable[str] = (),
) -> list[dict[str, str]]:
    """Copy configured extra resources into the bundle resource directory."""
    resources_root.mkdir(parents=True, exist_ok=True)
    reserved = set(reserved_names)
    records: list[dict[str, str]] = []
    root = project_root.resolve() if project_root is not None else None
    for entry in entries:
        source = entry.source
        if not source.exists():
            raise RuntimeError(
                f"[build].extra_resources source not found: {source}"
            )
        destination = entry.destination
        top_level = destination.split("/", 1)[0]
        if top_level in reserved:
            raise RuntimeError(
                "[build].extra_resources destination collides with a bundle "
                f"internal path: {destination}"
            )
        target = resources_root / destination
        _copy_extra_path(source, target, resources_root)
        if root is not None:
            try:
                label = source.relative_to(root).as_posix()
            except ValueError:
                label = str(source)
        else:
            label = str(source)
        records.append({"source": label, "destination": destination})
    return records


def replace_path(
    source: Path,
    target: Path,
    *,
    attempts: int = 50,
    delay: float = 0.1,
) -> None:
    """Replace *target* with *source*, retrying transient Windows locks.

    Antivirus and indexer filter drivers can briefly hold handles on freshly
    written files or directories, making ``os.replace`` fail with
    ``PermissionError`` (WinError 5/32). Retry briefly on Windows.
    """
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt >= attempts - 1:
                raise
            time.sleep(delay)
