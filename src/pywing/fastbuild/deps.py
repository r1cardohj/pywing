"""Dependency discovery, resolution, and copying for fast bundles."""

from __future__ import annotations

import ast
import importlib.metadata
import json
import shutil
import sys
import tomllib
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, cast

from packaging.markers import default_environment
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from pywing.plugins.config import (
    plugin_build_requirements,
    plugin_import_targets,
)
from pywing.project import FastBuildOptions, PywingProject

from .files import iter_project_python_files, local_top_level_names
from .hooks import HookRegistry
from .runtime import LogFn, say

# Runtime-only dependencies. Build/dev tooling such as click and watchdog stays
# out of the bundle unless the app itself declares it. packaging is required at
# runtime to enforce third-party plugin compatibility declarations.
RUNTIME_DEPENDENCIES = {
    "darwin": [
        "packaging",
        "pyobjc-framework-Cocoa",
        "pyobjc-framework-WebKit",
    ],
    "win32": ["packaging", "pywin32"],
    "linux": ["packaging"],
}

_INTERNAL_DISTRIBUTIONS = {"pywing"}
_IGNORED_FIRST_PARTS = ("__pycache__",)
_DIST_METADATA_SUFFIXES = (".dist-info", ".egg-info", ".data")
_MARKER_ENV = default_environment()


class DependencyError(RuntimeError):
    """Raised when a required build dependency cannot be resolved."""


@dataclass
class ResolvedPackage:
    name: str
    version: str
    dist: Any = field(repr=False)
    reasons: list[str] = field(default_factory=list)
    extras: set[str] = field(default_factory=set)
    hooks: list[str] = field(default_factory=list)


@dataclass
class DependencyPlan:
    packages: list[ResolvedPackage]
    warnings: list[str]
    excluded: list[str]
    runtime_hooks: list[Path]
    hooks_applied: list[dict[str, str]] = field(default_factory=list)
    excluded_modules: set[str] = field(default_factory=set)
    hidden_imports: set[str] = field(default_factory=set)


def _metadata_value(dist: Any, key: str) -> str:
    metadata = getattr(dist, "metadata", None)
    if metadata is not None:
        try:
            value = metadata.get(key)
        except Exception:  # noqa: BLE001
            value = None
        if value:
            return str(value)
    return ""


def distribution_name(dist: Any) -> str:
    raw = _metadata_value(dist, "Name") or str(getattr(dist, "name", "") or "")
    return canonicalize_name(raw) if raw else ""


def distribution_version(dist: Any) -> str:
    version = _metadata_value(dist, "Version")
    if version:
        return version
    try:
        return str(dist.version or "")
    except Exception:  # noqa: BLE001
        return ""


def _safe_relative(path: Path) -> Path | None:
    if path.is_absolute() or getattr(path, "drive", ""):
        return None
    parts: list[str] = []
    for part in path.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            return None
        parts.append(part)
    if not parts:
        return None
    return Path(*parts)


def _module_from_relative_file(rel: Path) -> str | None:
    name = rel.name
    if rel.suffix in {".py", ".pyi"} and "__pycache__" not in rel.parts:
        parts = list(rel.parts[:-1])
        if rel.stem != "__init__":
            parts.append(rel.stem)
        return ".".join(parts) or None
    if (
        rel.suffix in {".so", ".pyd", ".dll", ".dylib"}
        or ".cpython-" in name
        or ".abi3" in name
    ):
        stem = name.split(".", 1)[0]
        parts = list(rel.parts[:-1]) + [stem]
        return ".".join(parts) or None
    return None


def _is_editable_distribution(dist: Any) -> bool:
    try:
        raw = dist.read_text("direct_url.json")
    except Exception:  # noqa: BLE001
        raw = None
    if raw:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = {}
        if isinstance(data, dict) and data.get("dir_info", {}).get("editable"):
            return True
    for file in getattr(dist, "files", None) or ():
        name = Path(str(file)).name
        if name.startswith("__editable__") and name.endswith(".pth"):
            return True
    return False


class EnvironmentIndex:
    """Index distributions installed in the build environment."""

    def __init__(
        self,
        distributions: Iterable[Any] | None = None,
        *,
        project_name: str | None = None,
        warnings: list[str] | None = None,
    ) -> None:
        if distributions is None:
            distributions = importlib.metadata.distributions()
        self.by_name: dict[str, Any] = {}
        self.editable: set[str] = set()
        self.project_name = canonicalize_name(project_name) if project_name else None
        self.warnings = warnings if warnings is not None else []
        self._module_map: dict[str, set[str]] = defaultdict(set)

        for dist in distributions:
            name = distribution_name(dist)
            if not name or name in self.by_name:
                continue
            self.by_name[name] = dist
            if _is_editable_distribution(dist):
                self.editable.add(name)
            self._index_files(name, dist)
            self._index_top_level(name, dist)
        self._index_packages_distributions()

    def _index_files(self, name: str, dist: Any) -> None:
        for raw_file in getattr(dist, "files", None) or ():
            rel = _safe_relative(Path(str(raw_file)))
            if rel is None:
                continue
            first = rel.parts[0]
            if first in _IGNORED_FIRST_PARTS or first.endswith(_DIST_METADATA_SUFFIXES):
                continue
            module = _module_from_relative_file(rel)
            if not module:
                continue
            parts = module.split(".")
            for length in range(1, len(parts) + 1):
                self._module_map[".".join(parts[:length])].add(name)

    def _index_top_level(self, name: str, dist: Any) -> None:
        try:
            text = dist.read_text("top_level.txt")
        except Exception:  # noqa: BLE001
            text = None
        for line in (text or "").splitlines():
            module = line.strip()
            if module:
                self._module_map[module].add(name)

    def _index_packages_distributions(self) -> None:
        try:
            mapping = importlib.metadata.packages_distributions()
        except Exception:  # noqa: BLE001
            return
        for module, names in mapping.items():
            for name in names:
                key = canonicalize_name(name)
                if key in self.by_name:
                    self._module_map[module].add(key)

    def is_editable(self, name: str) -> bool:
        return canonicalize_name(name) in self.editable

    def is_project(self, name: str) -> bool:
        return bool(self.project_name and canonicalize_name(name) == self.project_name)

    def find_distribution_name(self, module_name: str) -> str | None:
        module_name = module_name.strip()
        if not module_name:
            return None
        parts = module_name.split(".")
        for length in range(len(parts), 0, -1):
            key = ".".join(parts[:length])
            names = self._module_map.get(key)
            if names:
                return sorted(names)[0]
        return None


@dataclass
class _AppMetadata:
    project_name: str | None
    version: str | None
    requirements: list[tuple[str, str]]


def _read_requirements_txt(path: Path) -> list[tuple[str, str]]:
    requirements: list[tuple[str, str]] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        requirements.append((line, "requirements.txt"))
    return requirements


def _read_app_metadata(
    project: PywingProject, options: FastBuildOptions
) -> _AppMetadata:
    pyproject_path = project.root / "pyproject.toml"
    requirements: list[tuple[str, str]] = []
    project_name: str | None = None
    version: str | None = None
    if pyproject_path.is_file():
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise DependencyError(f"could not read {pyproject_path}: {exc}") from exc
        project_table = data.get("project")
        if isinstance(project_table, dict):
            raw_name = project_table.get("name")
            project_name = str(raw_name) if raw_name else None
            raw_version = project_table.get("version")
            version = str(raw_version) if raw_version else None
            declared = project_table.get("dependencies") or []
            if not isinstance(declared, list) or not all(
                isinstance(item, str) for item in declared
            ):
                raise DependencyError(
                    "pyproject.toml [project].dependencies must be a list of strings"
                )
            for raw in declared:
                requirements.append(
                    (raw, "pyproject.toml [project].dependencies")
                )
            optional = project_table.get("optional-dependencies") or {}
            if not isinstance(optional, dict):
                raise DependencyError(
                    "pyproject.toml [project].optional-dependencies must be a table"
                )
            for extra in options.extras:
                if extra not in optional:
                    raise DependencyError(
                        f"[build].extras requested unknown optional dependency "
                        f"{extra!r} in pyproject.toml"
                    )
                entries = optional[extra]
                if not isinstance(entries, list) or not all(
                    isinstance(item, str) for item in entries
                ):
                    raise DependencyError(
                        f"pyproject.toml [project.optional-dependencies].{extra} "
                        "must be a list of strings"
                    )
                for raw in entries:
                    requirements.append(
                        (
                            raw,
                            f"pyproject.toml [project.optional-dependencies].{extra}",
                        )
                    )
    requirements_path = project.root / "requirements.txt"
    if not requirements and requirements_path.is_file():
        requirements.extend(_read_requirements_txt(requirements_path))
    return _AppMetadata(project_name, version, requirements)


def _marker_matches(req: Requirement, extras: Iterable[str]) -> bool:
    if req.marker is None:
        return True
    values = list(extras) or [""]
    for extra in values:
        environment = cast("dict[str, str]", dict(_MARKER_ENV))
        environment["extra"] = extra
        if req.marker.evaluate(environment):
            return True
    return False


def _extract_imports(path: Path, warnings: list[str]) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
    except (OSError, UnicodeDecodeError) as exc:
        warnings.append(f"could not read {path}: {exc}")
        return []
    except SyntaxError as exc:
        warnings.append(f"could not parse {path}: {exc}")
        return []

    modules: list[str] = []
    seen: set[str] = set()

    def _add(module: str | None) -> None:
        if not module:
            return
        module = module.strip()
        if module and module not in seen:
            seen.add(module)
            modules.append(module)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                _add(node.module)
        elif isinstance(node, ast.Call):
            func = node.func
            dynamic = False
            if isinstance(func, ast.Name) and func.id == "__import__":
                dynamic = True
            elif isinstance(func, ast.Attribute) and func.attr == "import_module":
                dynamic = True
            if dynamic and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    _add(first.value)
    return modules


def _requirement_reason(requirement: str, source: str) -> str:
    return f"{requirement!r} from {source}"


class DependencyResolver:
    def __init__(
        self,
        project: PywingProject,
        options: FastBuildOptions,
        *,
        distributions: Iterable[Any] | None = None,
        log: LogFn | None = None,
    ) -> None:
        self.project = project
        self.options = options
        self.log = log
        self.warnings: list[str] = []
        self._warning_set: set[str] = set()
        self.app_metadata = _read_app_metadata(project, options)
        self.index = EnvironmentIndex(
            distributions,
            project_name=self.app_metadata.project_name,
            warnings=self.warnings,
        )
        self.local_names = local_top_level_names(project)
        self.registry = HookRegistry(
            options.hookspath,
            project_root=project.root,
            warnings=self.warnings,
        )
        self.packages: dict[str, ResolvedPackage] = {}
        self.excluded_names: set[str] = set()
        self.excluded_labels: list[str] = []
        self.excluded_modules: set[str] = set()
        self.hidden_imports: set[str] = set()
        self.runtime_hooks: list[Path] = []
        self.hooks_applied: list[dict[str, str]] = []
        self._pending: deque[str] = deque()
        self._expanded_signature: dict[str, frozenset[str]] = {}
        self._hooks_run: set[str] = set()
        for raw in options.exclude_packages:
            self._add_exclusion(raw)
        for raw_hook in options.runtime_hooks:
            hook_path = Path(raw_hook).resolve()
            if not hook_path.is_file():
                raise DependencyError(
                    f"[build].runtime_hooks file not found: {hook_path}"
                )
            if hook_path not in self.runtime_hooks:
                self.runtime_hooks.append(hook_path)

    def _warn(self, message: str) -> None:
        if message in self._warning_set:
            return
        self._warning_set.add(message)
        self.warnings.append(message)

    def _add_exclusion(self, raw: str) -> None:
        raw = raw.strip()
        if not raw:
            return
        if raw not in self.excluded_labels:
            self.excluded_labels.append(raw)
        key = canonicalize_name(raw)
        self.excluded_names.add(key)
        self.excluded_modules.add(raw)
        self.packages.pop(key, None)

    def _is_internal(self, name: str) -> bool:
        return name in _INTERNAL_DISTRIBUTIONS or bool(
            self.index.project_name and name == self.index.project_name
        )

    def add_requirement(
        self,
        req: Requirement,
        reason: str,
        *,
        extras_context: Iterable[str] = (),
    ) -> None:
        name = canonicalize_name(req.name)
        if self._is_internal(name):
            return
        if name in self.excluded_names:
            return
        if not _marker_matches(req, extras_context):
            return
        dist = self.index.by_name.get(name)
        if dist is None:
            source = reason
            raise DependencyError(
                f"dependency {name!r} ({_requirement_reason(str(req), source)}) "
                "is not installed in the build environment. Run this command in "
                "the app's virtualenv (for example `uv run pyw build`)."
            )
        if self.index.is_editable(name) or self.index.is_project(name):
            self._warn(
                f"skipping editable distribution {name!r}; install it as a regular "
                "wheel or keep its source inside the app project"
            )
            return

        extras = set(getattr(req, "extras", ()) or ())
        package = self.packages.get(name)
        if package is None:
            package = ResolvedPackage(
                name=name,
                version=distribution_version(dist),
                dist=dist,
                reasons=[reason],
                extras=set(extras),
            )
            self.packages[name] = package
            self._pending.append(name)
            return
        if reason not in package.reasons:
            package.reasons.append(reason)
        new_extras = extras - package.extras
        if new_extras:
            package.extras.update(new_extras)
            self._pending.append(name)

    def _resolve_package_reference(self, raw: str, reason: str) -> bool:
        key = canonicalize_name(raw)
        if key in self.index.by_name:
            self.add_requirement(Requirement(key), reason)
            return True
        dist_name = self.index.find_distribution_name(raw)
        if dist_name is not None:
            self.add_requirement(Requirement(dist_name), reason)
            return True
        return False

    def _run_hook(self, package: ResolvedPackage) -> None:
        hook = self.registry.find(package.name)
        if hook is None:
            return
        package.hooks.append(hook.source.name)
        self.hooks_applied.append(
            {"package": package.name, "hook": hook.source.name}
        )
        reason_prefix = f"hook {hook.source.name} for {package.name}"

        for raw in hook.excludes:
            self._add_exclusion(raw)
        for module in hook.hidden_imports:
            self.hidden_imports.add(module)
            top = module.split(".", 1)[0]
            if top in self.local_names:
                continue
            if not self._resolve_package_reference(
                module, f"{reason_prefix} hidden_imports"
            ):
                self._warn(
                    f"hook {hook.source} hidden import {module!r} could not be "
                    "resolved to an installed distribution"
                )
        for raw in hook.include_distributions:
            if not self._resolve_package_reference(
                raw, f"{reason_prefix} include_distributions"
            ):
                raise DependencyError(
                    f"hook {hook.source} include_distributions entry {raw!r} is "
                    "not installed in the build environment"
                )
        for variable, references in (
            ("collect_submodules", hook.collect_submodules),
            ("collect_data_files", hook.collect_data_files),
            ("collect_dynamic_libs", hook.collect_dynamic_libs),
            ("copy_metadata", hook.copy_metadata),
        ):
            for raw in references:
                if not self._resolve_package_reference(
                    raw, f"{reason_prefix} {variable}"
                ):
                    self._warn(
                        f"hook {hook.source} {variable} entry {raw!r} could not "
                        "be resolved to an installed distribution"
                    )
        for runtime_hook in hook.runtime_hooks:
            if runtime_hook not in self.runtime_hooks:
                self.runtime_hooks.append(runtime_hook)

    def _expand_requires(self, package: ResolvedPackage) -> None:
        for raw_requirement in package.dist.requires or []:
            try:
                requirement = Requirement(raw_requirement)
            except InvalidRequirement:
                self._warn(
                    f"distribution {package.name!r} has an invalid Requires-Dist: "
                    f"{raw_requirement!r}"
                )
                continue
            self.add_requirement(
                requirement,
                f"required by {package.name}",
                extras_context=package.extras,
            )

    def _drain(self) -> None:
        while self._pending:
            name = self._pending.popleft()
            package = self.packages.get(name)
            if package is None:
                continue
            if name not in self._hooks_run:
                self._hooks_run.add(name)
                self._run_hook(package)
            signature = frozenset(package.extras)
            if self._expanded_signature.get(name) == signature:
                continue
            self._expanded_signature[name] = signature
            self._expand_requires(package)

    def _add_pywing_requirements(self) -> None:
        runtime_dependencies = RUNTIME_DEPENDENCIES.get(
            sys.platform, RUNTIME_DEPENDENCIES["linux"]
        )
        allowed = {canonicalize_name(name) for name in runtime_dependencies}
        if sys.platform == "darwin" and self.project.is_native_ui:
            # NativeView-only apps render via Metal and never create a WKWebView.
            allowed.discard("pyobjc-framework-webkit")
        dist = self.index.by_name.get("pywing")
        if dist is not None:
            raw_requirements = list(getattr(dist, "requires", None) or ())
        else:
            raw_requirements = list(runtime_dependencies)
        for raw in raw_requirements:
            try:
                requirement = Requirement(raw)
            except InvalidRequirement:
                self._warn(f"pywing has an invalid requirement: {raw!r}")
                continue
            if canonicalize_name(requirement.name) not in allowed:
                continue
            self.add_requirement(requirement, "pywing runtime dependency")

    def _add_plugin_build_requirements(self) -> None:
        try:
            requirements = plugin_build_requirements(self.project.plugins)
        except ValueError as exc:
            raise DependencyError(f"invalid [plugins] config: {exc}") from exc
        for raw in requirements:
            self.add_requirement(Requirement(raw), "plugin optional dependency")

    def _add_declared_requirements(self) -> None:
        for raw, source in self.app_metadata.requirements:
            try:
                requirement = Requirement(raw)
            except InvalidRequirement as exc:
                raise DependencyError(
                    f"invalid requirement {raw!r} in {source}: {exc}"
                ) from exc
            self.add_requirement(requirement, f"{source}: {req_summary(requirement)}")

    def _add_plugin_roots(self) -> None:
        try:
            targets = plugin_import_targets(self.project.plugins)
        except ValueError as exc:
            raise DependencyError(f"invalid [plugins] config: {exc}") from exc
        for module in targets:
            top = module.split(".", 1)[0]
            if top in self.local_names:
                continue
            dist_name = self.index.find_distribution_name(module)
            if dist_name is None:
                raise DependencyError(
                    f"plugin module {module!r} does not belong to an installed "
                    "distribution in the build environment"
                )
            self.add_requirement(
                Requirement(dist_name), f"plugin module {module!r}"
            )

    def _add_import_roots(self) -> None:
        stdlib = set(sys.stdlib_module_names) | set(sys.builtin_module_names)
        for path in iter_project_python_files(self.project):
            relative = path.relative_to(self.project.root).as_posix()
            for module in _extract_imports(path, self.warnings):
                top = module.split(".", 1)[0]
                if top in stdlib or top in self.local_names:
                    continue
                dist_name = self.index.find_distribution_name(module)
                if dist_name is None:
                    self._warn(
                        f"import {module!r} in {relative} does not map to an "
                        "installed distribution; add it to [build].include_packages "
                        "or a hook if it is needed dynamically"
                    )
                    continue
                self.add_requirement(
                    Requirement(dist_name), f"imported by {relative}"
                )

    def _add_explicit_roots(self) -> None:
        for raw in self.options.include_packages:
            if not self._resolve_package_reference(
                raw, "[build].include_packages"
            ):
                raise DependencyError(
                    f"[build].include_packages entry {raw!r} does not match an "
                    "installed distribution or module"
                )

    def resolve(self) -> DependencyPlan:
        self._add_pywing_requirements()
        self._add_declared_requirements()
        self._add_plugin_roots()
        self._add_plugin_build_requirements()
        self._add_import_roots()
        self._add_explicit_roots()
        self._drain()
        packages = sorted(self.packages.values(), key=lambda package: package.name)
        return DependencyPlan(
            packages=packages,
            warnings=list(self.warnings),
            excluded=list(self.excluded_labels),
            runtime_hooks=list(self.runtime_hooks),
            hooks_applied=list(self.hooks_applied),
            excluded_modules=set(self.excluded_modules),
            hidden_imports=set(self.hidden_imports),
        )


def req_summary(requirement: Requirement) -> str:
    extras = f"[{','.join(sorted(requirement.extras))}]" if requirement.extras else ""
    specifier = str(requirement.specifier)
    return f"{requirement.name}{extras}{specifier}"


def resolve_dependencies(
    project: PywingProject,
    options: FastBuildOptions | None = None,
    *,
    log: LogFn | None = None,
    distributions: Iterable[Any] | None = None,
) -> DependencyPlan:
    resolver = DependencyResolver(
        project,
        options or project.fast_options,
        distributions=distributions,
        log=log,
    )
    plan = resolver.resolve()
    if plan.packages:
        summary = ", ".join(
            f"{package.name} {package.version}" for package in plan.packages
        )
        say(log, f"[fast] dependencies ({len(plan.packages)}): {summary}")
    else:
        say(log, "[fast] dependencies: none")
    for warning in plan.warnings:
        say(log, f"[fast] warning: {warning}")
    return plan


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        root_resolved = root.resolve()
    except OSError:
        return False
    return resolved == root_resolved or root_resolved in resolved.parents


def _module_path_matches(rel: Path, module: str) -> bool:
    parts = tuple(part for part in module.split(".") if part)
    if not parts:
        return False
    rel_parts = rel.parts
    if len(rel_parts) >= len(parts) and rel_parts[: len(parts)] == parts:
        return True
    if len(rel_parts) == len(parts):
        last = rel_parts[-1]
        stem = last.split(".", 1)[0] if "." in last else Path(last).stem
        return rel_parts[:-1] + (stem,) == parts
    if len(rel_parts) == len(parts) + 1 and rel_parts[-2] == "__pycache__":
        base = rel_parts[-1].split(".", 1)[0]
        return rel_parts[:-2] + (base,) == parts
    return False


def _is_excluded_path(rel: Path, excluded_modules: set[str]) -> bool:
    return any(_module_path_matches(rel, module) for module in excluded_modules)


def _copy_file(source: Path, target: Path) -> bool:
    if not source.is_file():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return True


def _copy_dist_info(
    dist: Any,
    package: ResolvedPackage,
    site_packages: Path,
    owners: dict[str, str],
    plan: DependencyPlan,
    *,
    log: LogFn | None,
) -> int:
    dist_path = getattr(dist, "_path", None)
    if dist_path is None:
        return 0
    dist_path = Path(dist_path)
    if not dist_path.is_dir() or not dist_path.name.endswith(
        (".dist-info", ".egg-info")
    ):
        return 0
    copied = 0
    for source in sorted(dist_path.rglob("*")):
        if not source.is_file():
            continue
        rel_inside = source.relative_to(dist_path)
        rel = Path(dist_path.name) / rel_inside
        destination = site_packages / rel
        if not _path_is_within(destination, site_packages):
            continue
        key = rel.as_posix()
        owner = owners.get(key)
        if owner is not None and owner != package.name:
            message = (
                f"file {key} from {package.name} was already provided by {owner}; "
                "keeping the first copy"
            )
            if message not in plan.warnings:
                plan.warnings.append(message)
                say(log, f"[fast] warning: {message}")
            continue
        _copy_file(source, destination)
        owners[key] = package.name
        copied += 1
    return copied


def copy_dependencies(
    plan: DependencyPlan,
    site_packages: Path,
    *,
    log: LogFn | None = None,
) -> int:
    site_packages.mkdir(parents=True, exist_ok=True)
    owners: dict[str, str] = {}
    copied = 0
    for package in plan.packages:
        dist = package.dist
        for raw_file in getattr(dist, "files", None) or ():
            rel = _safe_relative(Path(str(raw_file)))
            if rel is None:
                continue
            if rel.parts[0].endswith(_DIST_METADATA_SUFFIXES):
                continue
            if _is_excluded_path(rel, plan.excluded_modules):
                continue
            source = Path(dist.locate_file(raw_file))
            destination = site_packages / rel
            if not _path_is_within(destination, site_packages):
                continue
            key = rel.as_posix()
            owner = owners.get(key)
            if owner is not None and owner != package.name:
                message = (
                    f"file {key} from {package.name} was already provided by "
                    f"{owner}; keeping the first copy"
                )
                if message not in plan.warnings:
                    plan.warnings.append(message)
                    say(log, f"[fast] warning: {message}")
                continue
            if _copy_file(source, destination):
                owners[key] = package.name
                copied += 1
        copied += _copy_dist_info(
            dist, package, site_packages, owners, plan, log=log
        )
    say(
        log,
        f"[fast] bundled {len(plan.packages)} Python packages ({copied} files)",
    )
    return copied
