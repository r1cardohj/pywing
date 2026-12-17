"""Package hooks for fast bundles.

A hook is a small Python file named ``hook-<distribution>.py`` that declares
extra modules, distributions, runtime hooks, or exclusions for special
packages. Hooks are executed at build time with a fresh module namespace.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from packaging.utils import canonicalize_name

HOOK_ENTRY_POINT_GROUP = "pywing.hooks"

_LIST_VARIABLES = (
    "hidden_imports",
    "include_distributions",
    "collect_submodules",
    "collect_data_files",
    "collect_dynamic_libs",
    "copy_metadata",
    "excludes",
)


@dataclass(frozen=True)
class HookSpec:
    source: Path
    hidden_imports: tuple[str, ...] = ()
    include_distributions: tuple[str, ...] = ()
    collect_submodules: tuple[str, ...] = ()
    collect_data_files: tuple[str, ...] = ()
    collect_dynamic_libs: tuple[str, ...] = ()
    copy_metadata: tuple[str, ...] = ()
    runtime_hooks: tuple[Path, ...] = ()
    excludes: tuple[str, ...] = ()


def _distribution_for_reference(reference: str):
    try:
        return importlib.metadata.distribution(reference)
    except importlib.metadata.PackageNotFoundError:
        top = reference.split(".", 1)[0]
        for name in importlib.metadata.packages_distributions().get(top, ()):
            try:
                return importlib.metadata.distribution(name)
            except importlib.metadata.PackageNotFoundError:
                continue
    raise RuntimeError(
        f"hook referenced package {reference!r}, which is not installed "
        "in the build environment"
    )


def _safe_reference(value: str, variable: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError(f"{variable} entries must be non-empty strings")
    return value.strip()


def collect_submodules(
    package: str, filter: Callable[[str], bool] | None = None
) -> list[str]:
    """Return importable submodule names for a package (for hook hidden_imports)."""
    package = _safe_reference(package, "collect_submodules")
    dist = _distribution_for_reference(package)
    modules: set[str] = set()
    for file in dist.files or ():
        rel = Path(str(file))
        if (
            rel.is_absolute()
            or ".." in rel.parts
            or not rel.parts
            or rel.parts[0].endswith((".dist-info", ".data", ".egg-info"))
            or rel.suffix != ".py"
            or "__pycache__" in rel.parts
        ):
            continue
        parts = list(rel.parts[:-1])
        if rel.stem != "__init__":
            parts.append(rel.stem)
        module = ".".join(parts)
        if not module:
            continue
        if module == package or module.startswith(package + "."):
            if filter is None or filter(module):
                modules.add(module)
    if not modules:
        modules.add(package)
    return sorted(modules)


def _package_reference(package: str, variable: str) -> list[str]:
    package = _safe_reference(package, variable)
    _distribution_for_reference(package)
    return [package]


def collect_data_files(package: str) -> list[str]:
    """Mark a package's data files for collection (all files are copied anyway)."""
    return _package_reference(package, "collect_data_files")


def collect_dynamic_libs(package: str) -> list[str]:
    """Mark a package's native libraries for collection."""
    return _package_reference(package, "collect_dynamic_libs")


def copy_metadata(package: str) -> list[str]:
    """Mark a package's ``.dist-info`` metadata for collection."""
    return _package_reference(package, "copy_metadata")


def _string_tuple(module: Any, variable: str, source: Path) -> tuple[str, ...]:
    value = getattr(module, variable, ())
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, Iterable):
        raise RuntimeError(
            f"hook {source} variable {variable!r} must be a list of strings"
        )
    items = tuple(value)
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise RuntimeError(
                f"hook {source} variable {variable!r} must contain non-empty strings"
            )
    return tuple(item.strip() for item in items)


def _runtime_hook_paths(
    raw_paths: tuple[str, ...], hook_path: Path, project_root: Path
) -> tuple[Path, ...]:
    resolved: list[Path] = []
    for raw in raw_paths:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            candidates = [candidate]
        else:
            candidates = [
                hook_path.parent / candidate,
                project_root / candidate,
            ]
        found = next((item for item in candidates if item.is_file()), None)
        if found is None:
            raise RuntimeError(
                f"runtime hook {raw!r} declared by {hook_path} was not found"
            )
        resolved.append(found.resolve())
    return tuple(resolved)


def load_hook(path: Path, *, project_root: Path) -> HookSpec:
    module_name = "pywing_hook_" + "".join(
        character if character.isalnum() else "_" for character in path.stem
    )
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load hook file: {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"failed to execute hook {path}: {exc}") from exc

    values = {
        variable: _string_tuple(module, variable, path)
        for variable in _LIST_VARIABLES
    }
    raw_runtime_hooks = _string_tuple(module, "runtime_hooks", path)
    runtime_hooks = _runtime_hook_paths(raw_runtime_hooks, path, project_root)
    return HookSpec(
        source=path,
        hidden_imports=values["hidden_imports"],
        include_distributions=values["include_distributions"],
        collect_submodules=values["collect_submodules"],
        collect_data_files=values["collect_data_files"],
        collect_dynamic_libs=values["collect_dynamic_libs"],
        copy_metadata=values["copy_metadata"],
        runtime_hooks=runtime_hooks,
        excludes=values["excludes"],
    )


class HookRegistry:
    """Discover hook files from user hookspath, entry points, and built-ins."""

    def __init__(
        self,
        hookspath: Iterable[Path],
        *,
        project_root: Path,
        warnings: list[str],
    ) -> None:
        self.project_root = project_root
        self.warnings = warnings
        self._paths: dict[str, Path] = {}
        self._cache: dict[str, HookSpec | None] = {}

        directories: list[Path] = []
        for raw in hookspath:
            directory = Path(raw).expanduser().resolve()
            if not directory.is_dir():
                raise RuntimeError(
                    f"[build].hookspath directory not found: {directory}"
                )
            directories.append(directory)

        try:
            entry_points = importlib.metadata.entry_points(
                group=HOOK_ENTRY_POINT_GROUP
            )
        except Exception as exc:  # noqa: BLE001
            entry_points = ()
            warnings.append(f"could not read {HOOK_ENTRY_POINT_GROUP} entry points: {exc}")
        for entry_point in entry_points:
            try:
                loaded = entry_point.load()
                value = loaded() if callable(loaded) else loaded
                if isinstance(value, (str, Path)):
                    value = [value]
                for directory in value:
                    directories.append(Path(directory).expanduser().resolve())
            except Exception as exc:  # noqa: BLE001
                warnings.append(
                    f"failed to load hook provider {entry_point.name!r}: {exc}"
                )

        directories.append(Path(__file__).resolve().parent / "builtin_hooks")
        for directory in directories:
            if not directory.is_dir():
                continue
            for hook_path in sorted(directory.glob("hook-*.py")):
                key = canonicalize_name(hook_path.stem[len("hook-") :])
                self._paths.setdefault(key, hook_path)

    def find(self, distribution_name: str) -> HookSpec | None:
        key = canonicalize_name(distribution_name)
        if key in self._cache:
            return self._cache[key]
        hook_path = self._paths.get(key)
        if hook_path is None:
            self._cache[key] = None
            return None
        hook = load_hook(hook_path, project_root=self.project_root)
        self._cache[key] = hook
        return hook
