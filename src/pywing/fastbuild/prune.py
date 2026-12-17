"""Prune unused modules and data from bundled pywin32 on Windows.

The pruner builds a static import graph from the application sources, the
bundled pywing runtime, plugins, runtime hooks, and hook hidden imports.
Only reachable pywin32 modules (plus pywin32's runtime bootstrap helpers and
DLL directory) are kept; unused subpackages, docs, tests, demos, and static
libraries are removed. Analysis failures skip pruning and keep pywin32 intact.
"""

from __future__ import annotations

import shutil
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .runtime import LogFn, say
from .stdlib import (
    _resolve_dynamic_relative,
    _resolve_relative_targets,
    _scan_python_file,
)

_PYWIN32_RUNTIME_SEEDS = (
    "pywintypes",
    "pythoncom",
    "pywin32_bootstrap",
)
_PYWIN32_IMPLICIT_TOP_LEVEL_KEEP = frozenset({"pywin32_system32"})
_PYWIN32_ALWAYS_REMOVE_DIRS = frozenset(
    {"demos", "demo", "test", "tests", "scripts", "include", "html"}
)
_PYWIN32_ALWAYS_REMOVE_SUFFIXES = frozenset({".chm", ".lib", ".pdb", ".html", ".htm"})
_PYWIN32_CODE_SUFFIXES = frozenset({".py", ".pyc", ".pyo", ".pyd", ".so"})
_PYWIN32_WIN32COM_DYNAMIC = (
    "win32com.client.dynamic",
    "win32com.client.gencache",
    "win32com.client.genpy",
    "win32com.server.policy",
    "win32com.server.util",
)


class _PruneAbort(RuntimeError):
    pass


@dataclass
class PruneResult:
    pruned: bool = False
    removed_files: int = 0
    removed_bytes: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Resolved:
    name: str
    kind: str  # "python" or "extension" or "namespace"
    path: Path | None
    is_package: bool = False


def _normalize_rel(raw: object) -> Path | None:
    text = str(raw).replace("\\", "/")
    path = Path(text)
    if path.is_absolute() or not path.parts:
        return None
    parts: list[str] = []
    for part in path.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            return None
        parts.append(part)
    return Path(*parts) if parts else None


def _pth_search_roots(site_packages: Path) -> list[Path]:
    roots = [site_packages.resolve()]
    for pth in sorted(site_packages.glob("*.pth")):
        try:
            lines = pth.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            entry = line.strip().replace("\\", "/")
            if not entry or entry.startswith("#") or entry.startswith("import "):
                continue
            candidate = (site_packages / entry).resolve()
            try:
                candidate.relative_to(site_packages.resolve())
            except ValueError:
                continue
            if candidate.is_dir() and candidate not in roots:
                roots.append(candidate)
    return roots


class _Pywin32Pruner:
    def __init__(
        self,
        site_packages: Path,
        *,
        owned_files: set[Path],
        app_dir: Path,
        entry_path: Path | None,
        bootstrap_path: Path | None,
        runtime_hook_paths: tuple[Path, ...],
        seed_modules: tuple[str, ...],
        hidden_imports: tuple[str, ...],
    ) -> None:
        self.site_packages = site_packages.resolve()
        self.owned_files = {path.resolve() for path in owned_files}
        self.app_dir = app_dir.resolve()
        self.entry_path = entry_path.resolve() if entry_path else None
        self.bootstrap_path = bootstrap_path.resolve() if bootstrap_path else None
        self.runtime_hook_paths = tuple(
            path.resolve() for path in runtime_hook_paths
        )
        self.seed_modules = seed_modules
        self.hidden_imports = hidden_imports
        self.search_roots = _pth_search_roots(self.site_packages)
        self._resolve_cache: dict[str, _Resolved | None] = {}
        self._queued: set[str] = set()
        self._queue: deque[str] = deque()
        self._scanned: set[Path] = set()
        self._kept_files: set[Path] = set()
        self._kept_modules: set[str] = set()

    def _resolve(self, name: str) -> _Resolved | None:
        if name in self._resolve_cache:
            return self._resolve_cache[name]
        parts = tuple(part for part in name.split(".") if part)
        if not parts or any(not part.isidentifier() for part in parts):
            self._resolve_cache[name] = None
            return None
        result: _Resolved | None = None
        for root in self.search_roots:
            base = root.joinpath(*parts)
            init_file = base / "__init__.py"
            if init_file.is_file():
                result = _Resolved(
                    name=name,
                    kind="python",
                    path=init_file.resolve(),
                    is_package=True,
                )
                break
            module_file = base.with_suffix(".py")
            if module_file.is_file():
                result = _Resolved(
                    name=name,
                    kind="python",
                    path=module_file.resolve(),
                    is_package=False,
                )
                break
            parent = base.parent
            if parent.is_dir():
                try:
                    children = sorted(parent.iterdir())
                except OSError:
                    children = []
                for child in children:
                    if not child.is_file():
                        continue
                    if child.name.endswith((".pyd", ".so")):
                        stem = child.name.split(".", 1)[0]
                        if stem == parts[-1]:
                            result = _Resolved(
                                name=name,
                                kind="extension",
                                path=child.resolve(),
                            )
                            break
                if result is not None:
                    break
            if base.is_dir():
                result = _Resolved(
                    name=name, kind="namespace", path=None, is_package=True
                )
                break
        self._resolve_cache[name] = result
        return result

    def _enqueue(self, name: str) -> None:
        name = name.strip()
        if not name or name == "__main__" or name.startswith("__main__."):
            return
        parts = name.split(".")
        if any(not part.isidentifier() for part in parts):
            return
        for index in range(1, len(parts) + 1):
            prefix = ".".join(parts[:index])
            if prefix in self._queued:
                continue
            self._queued.add(prefix)
            self._queue.append(prefix)

    def _scan_file(
        self,
        path: Path,
        *,
        module_name: str | None,
        is_package: bool,
        scan_main_guard: bool,
    ) -> None:
        resolved = path.resolve()
        if resolved in self._scanned or not resolved.is_file():
            return
        self._scanned.add(resolved)
        try:
            absolute, relative, dynamic_relative, _nonliteral = _scan_python_file(
                resolved, scan_main_guard=scan_main_guard
            )
        except Exception as exc:  # noqa: BLE001 - abort safely
            raise _PruneAbort(f"could not parse {resolved}: {exc}") from exc
        for imported in absolute:
            self._enqueue(imported)
        for level, rel_module, aliases in relative:
            for target in _resolve_relative_targets(
                module_name, is_package, level, rel_module, aliases
            ):
                self._enqueue(target)
        for target, package, _line in dynamic_relative:
            if package is not None:
                for resolved_target in _resolve_dynamic_relative(target, package):
                    self._enqueue(resolved_target)

    def _module_name_in_app(self, path: Path) -> str | None:
        resolved = path.resolve()
        roots: list[Path] = []
        if self.entry_path is not None:
            roots.append(self.entry_path.parent)
        roots.append(self.app_dir)
        for root in roots:
            try:
                rel = resolved.relative_to(root.resolve())
            except ValueError:
                continue
            if rel.parts and rel.parts[0] == "site-packages":
                continue
            parts = list(rel.with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts.pop()
            if parts and all(part.isidentifier() for part in parts):
                return ".".join(parts)
        return None

    def _module_name_in_site(self, path: Path) -> str | None:
        resolved = path.resolve()
        roots = [self.site_packages, *self.search_roots]
        for root in roots:
            try:
                rel = resolved.relative_to(root.resolve())
            except ValueError:
                continue
            parts = list(rel.with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts.pop()
            if parts and all(part.isidentifier() for part in parts):
                return ".".join(parts)
        return None

    def _drain(self) -> None:
        while self._queue:
            name = self._queue.popleft()
            module = self._resolve(name)
            if module is None or module.path is None:
                continue
            resolved_path = module.path.resolve()
            if resolved_path in self.owned_files:
                self._kept_files.add(resolved_path)
                self._kept_modules.add(name)
            if module.kind == "python":
                self._scan_file(
                    resolved_path,
                    module_name=name,
                    is_package=module.is_package,
                    scan_main_guard=False,
                )

    def _seed(self) -> None:
        for module in self.seed_modules:
            self._enqueue(module)
        for module in self.hidden_imports:
            self._enqueue(module)
        for module in _PYWIN32_RUNTIME_SEEDS:
            self._enqueue(module)
        if self.bootstrap_path is not None and self.bootstrap_path.is_file():
            self._scan_file(
                self.bootstrap_path,
                module_name=None,
                is_package=False,
                scan_main_guard=False,
            )
        for hook in self.runtime_hook_paths:
            if hook.is_file():
                self._scan_file(
                    hook,
                    module_name=None,
                    is_package=False,
                    scan_main_guard=False,
                )
        pywing_dir = self.site_packages / "pywing"
        if pywing_dir.is_dir():
            for path in sorted(pywing_dir.rglob("*.py")):
                if "__pycache__" in path.parts:
                    continue
                self._scan_file(
                    path,
                    module_name=self._module_name_in_site(path),
                    is_package=path.name == "__init__.py",
                    scan_main_guard=False,
                )
        if self.app_dir.is_dir():
            for path in sorted(self.app_dir.rglob("*.py")):
                if "__pycache__" in path.parts:
                    continue
                resolved = path.resolve()
                if resolved.is_relative_to(self.site_packages):
                    continue
                if resolved in self._scanned:
                    continue
                self._scan_file(
                    path,
                    module_name=self._module_name_in_app(path),
                    is_package=path.name == "__init__.py",
                    scan_main_guard=True,
                )

    def _keep_dynamic_pywin32(self) -> None:
        uses_win32com = any(
            name == "win32com" or name.startswith("win32com.")
            for name in self._kept_modules
        )
        if not uses_win32com:
            return
        for module in _PYWIN32_WIN32COM_DYNAMIC:
            self._enqueue(module)
        for name in ("win32comext.shell.shell", "win32comext.shell.shellcon"):
            self._enqueue(name)

    def analyze(self) -> None:
        self._seed()
        self._drain()
        self._keep_dynamic_pywin32()
        self._drain()


def _always_removed(rel: Path) -> bool:
    lowered = [part.lower() for part in rel.parts[:-1]]
    if any(part in _PYWIN32_ALWAYS_REMOVE_DIRS for part in lowered):
        return True
    if rel.name.lower() == "pywin32.chm":
        return True
    return rel.suffix.lower() in _PYWIN32_ALWAYS_REMOVE_SUFFIXES


def prune_pywin32(
    site_packages: Path,
    *,
    pywin32_files: Iterable[object],
    app_dir: Path,
    entry_path: Path | None = None,
    bootstrap_path: Path | None = None,
    runtime_hook_paths: Iterable[Path] = (),
    seed_modules: Iterable[str] = (),
    hidden_imports: Iterable[str] = (),
    enabled: bool = True,
    log: LogFn | None = None,
) -> PruneResult:
    """Remove unreachable pywin32 modules and non-runtime data files."""
    if not enabled:
        return PruneResult()
    site_packages = site_packages.resolve()
    owned_rel: list[Path] = []
    owned_abs: set[Path] = set()
    for raw in pywin32_files:
        rel = _normalize_rel(raw)
        if rel is None:
            continue
        path = site_packages / rel
        if path.is_file():
            owned_rel.append(rel)
            owned_abs.add(path.resolve())
    if not owned_rel:
        return PruneResult()

    result = PruneResult()
    try:
        pruner = _Pywin32Pruner(
            site_packages,
            owned_files=owned_abs,
            app_dir=app_dir,
            entry_path=entry_path,
            bootstrap_path=bootstrap_path,
            runtime_hook_paths=tuple(runtime_hook_paths),
            seed_modules=tuple(seed_modules),
            hidden_imports=tuple(hidden_imports),
        )
        pruner.analyze()
        kept_files = {path.resolve() for path in pruner._kept_files}
    except Exception as exc:  # noqa: BLE001 - safe fallback
        warning = f"pywin32 pruning skipped: {exc}"
        result.warnings.append(warning)
        say(log, f"[fast] warning: {warning}")
        return result

    kept_rels: set[Path] = set()
    for rel in owned_rel:
        resolved = (site_packages / rel).resolve()
        if resolved in kept_files:
            kept_rels.add(rel)
    retained_dirs: set[Path] = set()
    retained_tops: set[str] = set()
    for rel in kept_rels:
        if len(rel.parts) > 1:
            retained_tops.add(rel.parts[0])
            for index in range(1, len(rel.parts)):
                retained_dirs.add(Path(*rel.parts[:index]))

    def remove(rel: Path) -> None:
        path = site_packages / rel
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        try:
            path.unlink()
        except OSError:
            return
        result.removed_files += 1
        result.removed_bytes += size

    for rel in sorted(owned_rel):
        path = site_packages / rel
        if not path.is_file():
            continue
        top = rel.parts[0]
        if _always_removed(rel):
            remove(rel)
            continue
        if len(rel.parts) == 1:
            if rel.suffix.lower() in _PYWIN32_CODE_SUFFIXES and rel not in kept_rels:
                remove(rel)
            continue
        if top.endswith((".dist-info", ".egg-info", ".data")):
            continue
        if top in _PYWIN32_IMPLICIT_TOP_LEVEL_KEEP:
            if "__pycache__" in rel.parts:
                remove(rel)
            continue
        if top not in retained_tops:
            remove(rel)
            continue
        if "__pycache__" in rel.parts:
            remove(rel)
            continue
        if rel.suffix.lower() in _PYWIN32_CODE_SUFFIXES:
            if rel not in kept_rels:
                remove(rel)
            continue
        parent = Path(*rel.parts[:-1])
        if parent not in retained_dirs:
            remove(rel)

    # Remove now-empty directories inside site-packages, deepest first.
    for directory in sorted(
        (path for path in site_packages.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        if directory.name == "__pycache__":
            shutil.rmtree(directory, ignore_errors=True)
            continue
        try:
            if not any(directory.iterdir()):
                directory.rmdir()
        except OSError:
            pass

    result.pruned = True
    if result.removed_files:
        say(
            log,
            f"[fast] pruned pywin32: kept {len(kept_rels)} modules, removed "
            f"{result.removed_files} files "
            f"({result.removed_bytes / (1024 * 1024):.1f} MB)",
        )
    return result
