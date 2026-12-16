"""Static standard-library pruning for fast bundles.

The approach follows PyInstaller's analysis model rather than deleting a fixed
list of "unused" packages:

* Build a module graph starting from the application entry script, project
  sources, the generated bootstrap, runtime hooks, configured plugin roots,
  and a protected Python startup set (PyInstaller's ``PY3_BASE_MODULES`` plus
  the modules our bootstrap needs).
* Follow absolute/relative imports, ``from package import submodule`` aliases,
  function-level and conditional imports, and string-literal calls to
  ``importlib.import_module()`` / ``__import__()``.
* Include C-level implied modules (mirroring PyInstaller's ``get_implies()``)
  and a few stdlib hooks (``encodings`` dynamically loads codecs; ``xml`` and
  ``sqlite3`` have dynamic submodules; ``_elementtree`` pulls ``pyexpat`` and
  ``xml.etree``).
* Remove only unreachable ``.py`` and extension (``.so``/``.pyd``) files from
  the bundled runtime. Non-code data and unknown files are left untouched.

Dynamic imports that cannot be resolved statically produce warnings for
user-authored code. ``include_stdlib`` seeds/collects modules explicitly,
``exclude_stdlib`` forces modules out (except startup-critical ones), and
``prune_stdlib = false`` disables pruning completely. Any parse or analysis
failure aborts pruning and leaves the standard library intact.
"""

from __future__ import annotations

import ast
import re
import sys
import tokenize
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

from .runtime import LogFn, say

# Mirrors PyInstaller's PY3_BASE_MODULES plus modules imported by our
# bootstrap. These are always retained and cannot be explicitly excluded.
BASE_STDLIB_MODULES: tuple[str, ...] = (
    "_collections_abc",
    "_weakrefset",
    "abc",
    "codecs",
    "collections",
    "copyreg",
    "encodings",
    "enum",
    "functools",
    "genericpath",
    "io",
    "heapq",
    "keyword",
    "linecache",
    "locale",
    "ntpath",
    "operator",
    "os",
    "posixpath",
    "re",
    "reprlib",
    "stat",
    "traceback",
    "types",
    "weakref",
    "warnings",
    "sre_compile",
    "sre_constants",
    "sre_parse",
    "importlib",
    "site",
    "runpy",
    "_sitebuiltins",
)

# Mirrors PyInstaller's modulegraph get_implies() for CPython C-level
# dependencies, plus stdlib hooks for platform modules that import siblings
# without visible Python imports.
IMPLIED_STDLIB_MODULES: dict[str, tuple[str, ...]] = {
    "_curses": ("curses",),
    "posix": ("resource",),
    "gc": ("time",),
    "time": ("_strptime",),
    "datetime": ("time",),
    "parser": ("copyreg",),
    "codecs": ("encodings",),
    "_sre": ("copy", "re"),
    "zipimport": ("zlib",),
    "_datetime": ("time", "_strptime"),
    "_json": ("json.decoder",),
    "_pickle": ("codecs", "copyreg", "_compat_pickle"),
    "_posixsubprocess": ("gc",),
    "_ssl": ("socket",),
    "_ctypes": ("ctypes._layout",),
    "math": ("_math_integer",),
    "xml.dom.domreg": ("xml.dom.minidom",),
    "xml.etree.cElementTree": ("xml.etree.ElementTree",),
}

# Mirrors excludedimports from PyInstaller's standard-library hooks. These
# imports are only needed in optional/debug/main paths and pull in large
# test/debugging modules otherwise.
HOOK_EXCLUDED_IMPORTS: dict[str, tuple[str, ...]] = {
    "pickle": ("argparse", "doctest"),
    "difflib": ("doctest",),
    "heapq": ("doctest",),
    "multiprocessing.util": ("test",),
    "_osx_support": ("distutils",),
    "webbrowser": ("_ios_support",),
    # CLI/interactive-only paths inside stdlib modules: bundled apps execute
    # through bootstrap.py, never the interactive interpreter or module CLIs.
    "ast": ("argparse",),
    "inspect": ("argparse",),
    "tokenize": ("argparse",),
    "dis": ("argparse",),
    "tarfile": ("argparse",),
    "zipfile": ("argparse",),
    "gzip": ("argparse",),
    "py_compile": ("argparse",),
    "calendar": ("argparse",),
    "_sitebuiltins": ("pydoc",),
    "site": ("readline", "rlcompleter"),
    # Optional protocols / CLI helpers / test-only paths in stdlib modules.
    "multiprocessing.connection": ("xmlrpc.client",),
    "random": ("statistics",),
    # Bundled distributions are unpacked into directories, not zip archives.
    "importlib.metadata": ("zipfile",),
}
if sys.platform != "darwin":
    HOOK_EXCLUDED_IMPORTS["platform"] = ("plistlib",)
    HOOK_EXCLUDED_IMPORTS["sysconfig"] = ("_osx_support",)


class StdlibPruneError(RuntimeError):
    """Raised for invalid explicit stdlib configuration."""


@dataclass(frozen=True)
class StdlibLayout:
    root: Path
    extension_dirs: tuple[Path, ...]


@dataclass
class StdlibPruneResult:
    pruned: bool = False
    kept_modules: int = 0
    removed_files: int = 0
    removed_bytes: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _ResolvedModule:
    name: str
    kind: str  # "python", "extension", or "namespace"
    path: Path | None
    is_package: bool = False
    is_stdlib: bool = False


class _ScanAbort(RuntimeError):
    pass


def find_stdlib_layout(runtime_dir: Path) -> StdlibLayout | None:
    """Locate the standard library and extension-module directories."""
    lib = runtime_dir / "lib"
    if lib.is_dir():
        candidates = sorted(
            (
                entry
                for entry in lib.iterdir()
                if entry.is_dir() and re.fullmatch(r"python\d+\.\d+", entry.name)
            ),
            key=lambda entry: entry.name,
        )
        if candidates:
            preferred = f"python{sys.version_info.major}.{sys.version_info.minor}"
            root = next(
                (entry for entry in candidates if entry.name == preferred),
                candidates[0],
            )
            extension_dirs: list[Path] = []
            for candidate in (root / "lib-dynload", runtime_dir / "DLLs"):
                if candidate.is_dir():
                    extension_dirs.append(candidate.resolve())
            return StdlibLayout(root.resolve(), tuple(extension_dirs))

    windows_lib = runtime_dir / "Lib"
    if windows_lib.is_dir():
        extension_dirs = [
            candidate.resolve()
            for candidate in (runtime_dir / "DLLs", windows_lib / "lib-dynload")
            if candidate.is_dir()
        ]
        return StdlibLayout(windows_lib.resolve(), tuple(extension_dirs))
    return None


def _extension_module_name(filename: str) -> str | None:
    if not filename.endswith((".so", ".pyd")):
        return None
    name = filename.split(".", 1)[0]
    return name or None


def _is_main_guard(test: ast.expr) -> bool:
    if not (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
    ):
        return False
    sides = (test.left, test.comparators[0])
    has_name = any(
        isinstance(side, ast.Name) and side.id == "__name__" for side in sides
    )
    has_main = any(
        isinstance(side, ast.Constant) and side.value == "__main__"
        for side in sides
    )
    return has_name and has_main


def _is_type_checking_guard(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    if isinstance(test, ast.Attribute):
        return test.attr == "TYPE_CHECKING"
    return False


def _dynamic_import_call_label(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name) and func.id in {"__import__", "import_module"}:
        return func.id
    if isinstance(func, ast.Attribute) and func.attr in {
        "__import__",
        "import_module",
    }:
        return func.attr
    return None


class _ImportCollector(ast.NodeVisitor):
    def __init__(self, *, scan_main_guard: bool) -> None:
        self.scan_main_guard = scan_main_guard
        self.absolute: list[str] = []
        self.relative: list[tuple[int, str, tuple[str, ...]]] = []
        self.dynamic_relative: list[tuple[str, str | None, int]] = []
        self.nonliteral_dynamic: list[tuple[int, str]] = []

    def visit_If(self, node: ast.If) -> None:
        if _is_type_checking_guard(node.test):
            for child in node.orelse:
                self.visit(child)
            return
        if not self.scan_main_guard and _is_main_guard(node.test):
            for child in node.orelse:
                self.visit(child)
            return
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name:
                self.absolute.append(alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0:
            if node.module:
                self.absolute.append(node.module)
                for alias in node.names:
                    if alias.name != "*" and alias.name.isidentifier():
                        self.absolute.append(f"{node.module}.{alias.name}")
            return
        names = tuple(
            alias.name
            for alias in node.names
            if alias.name != "*" and alias.name.isidentifier()
        )
        self.relative.append((node.level, node.module or "", names))

    def visit_Call(self, node: ast.Call) -> None:
        label = _dynamic_import_call_label(node.func)
        if label is not None:
            first = node.args[0] if node.args else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                target = first.value
                if target.startswith("."):
                    if label == "import_module":
                        package_expr: ast.expr | None = None
                        if len(node.args) >= 2:
                            package_expr = node.args[1]
                        else:
                            for keyword in node.keywords:
                                if keyword.arg == "package":
                                    package_expr = keyword.value
                                    break
                        package = (
                            package_expr.value
                            if isinstance(package_expr, ast.Constant)
                            and isinstance(package_expr.value, str)
                            else None
                        )
                        self.dynamic_relative.append(
                            (target, package, node.lineno)
                        )
                    else:
                        self.nonliteral_dynamic.append((node.lineno, label))
                elif target:
                    self.absolute.append(target)
            else:
                self.nonliteral_dynamic.append((node.lineno, label))
        self.generic_visit(node)


def _scan_python_file(
    path: Path, *, scan_main_guard: bool
) -> tuple[
    list[str],
    list[tuple[int, str, tuple[str, ...]]],
    list[tuple[str, str | None, int]],
    list[tuple[int, str]],
]:
    try:
        with tokenize.open(path) as handle:
            source = handle.read()
        tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError) as exc:
        raise _ScanAbort(f"could not parse {path.name}: {exc}") from exc
    collector = _ImportCollector(scan_main_guard=scan_main_guard)
    collector.visit(tree)
    return (
        collector.absolute,
        collector.relative,
        collector.dynamic_relative,
        collector.nonliteral_dynamic,
    )


def _resolve_relative_targets(
    module_name: str | None,
    is_package: bool,
    level: int,
    rel_module: str,
    aliases: tuple[str, ...],
) -> list[str]:
    if not module_name:
        return []
    package = module_name if is_package else module_name.rpartition(".")[0]
    if not package:
        return []
    parts = package.split(".")
    if level < 1 or level > len(parts):
        return []
    base = ".".join(parts[: len(parts) - level + 1])
    if rel_module:
        base = f"{base}.{rel_module}" if base else rel_module
    targets = [base] if base else []
    for alias in aliases:
        if alias.isidentifier() and base:
            targets.append(f"{base}.{alias}")
    return targets


def _resolve_dynamic_relative(name: str, package: str | None) -> list[str]:
    if package is None or not package:
        return []
    dots = len(name) - len(name.lstrip("."))
    if dots < 1:
        return []
    parts = package.split(".")
    if dots > len(parts):
        return []
    remainder = name[dots:]
    base = ".".join(parts[: len(parts) - dots + 1])
    if remainder:
        if any(not part.isidentifier() for part in remainder.split(".")):
            return []
        base = f"{base}.{remainder}" if base else remainder
    return [base] if base else []


def _index_stdlib_names(layout: StdlibLayout) -> set[str]:
    names: set[str] = set()
    extension_dirs = tuple(directory.resolve() for directory in layout.extension_dirs)
    for path in layout.root.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        resolved = path.resolve()
        try:
            rel = resolved.relative_to(layout.root)
        except ValueError:
            continue
        if not rel.parts or "site-packages" in rel.parts:
            continue
        if any(resolved.is_relative_to(directory) for directory in extension_dirs):
            continue
        parts = list(rel.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        if parts:
            names.add(".".join(parts))
    for directory in extension_dirs:
        try:
            children = list(directory.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_file():
                continue
            extension_name = _extension_module_name(child.name)
            if extension_name:
                names.add(extension_name)
    return names


class _StdlibPruner:
    def __init__(
        self,
        layout: StdlibLayout,
        *,
        app_dir: Path,
        runtime_dir: Path,
        entry_path: Path | None,
        bootstrap_path: Path | None,
        runtime_hook_paths: tuple[Path, ...],
        seed_modules: tuple[str, ...],
        include: tuple[str, ...],
        exclude: tuple[str, ...],
        log: LogFn | None,
    ) -> None:
        self.layout = layout
        self.app_dir = app_dir.resolve()
        self.site_packages = (app_dir / "site-packages").resolve()
        self.runtime_dir = runtime_dir.resolve()
        self.entry_path = entry_path.resolve() if entry_path is not None else None
        self.bootstrap_path = (
            bootstrap_path.resolve() if bootstrap_path is not None else None
        )
        self.runtime_hook_paths = tuple(path.resolve() for path in runtime_hook_paths)
        self.user_files: set[Path] = set(self.runtime_hook_paths)
        self.seed_modules = seed_modules
        self.include = include
        self.exclude = exclude
        self.log = log

        search_roots: list[Path] = []
        if self.entry_path is not None:
            search_roots.append(self.entry_path.parent)
        search_roots.append(layout.root)
        search_roots.extend(layout.extension_dirs)
        search_roots.append(self.site_packages)
        search_roots.append(self.app_dir)
        deduped: list[Path] = []
        seen_roots: set[Path] = set()
        for root in search_roots:
            resolved_root = root.resolve()
            if resolved_root not in seen_roots:
                seen_roots.add(resolved_root)
                deduped.append(resolved_root)
        self.search_roots = deduped
        self.script_search_roots: list[Path] = []
        for root in (
            self.entry_path.parent if self.entry_path is not None else None,
            self.app_dir,
        ):
            if root is None:
                continue
            resolved_root = root.resolve()
            if resolved_root not in self.script_search_roots:
                self.script_search_roots.append(resolved_root)

        self._resolve_cache: dict[str, _ResolvedModule | None] = {}
        self._package_submodule_cache: dict[str, list[str]] = {}
        self._queued: set[str] = set()
        self._queue: deque[str] = deque()
        self._scanned_files: set[Path] = set()
        self._kept_files: set[Path] = set()
        self._kept_module_names: set[str] = set()
        self._nonliteral_dynamic: dict[Path, list[int]] = {}
        self._warnings: list[str] = []
        self._excluded: list[str] = []
        self._stdlib_names = _index_stdlib_names(layout)

    # -- configuration -------------------------------------------------

    @staticmethod
    def _is_protected(name: str) -> bool:
        return any(
            base == name or base.startswith(name + ".")
            for base in BASE_STDLIB_MODULES
        )

    def _stdlib_name_exists(self, name: str) -> bool:
        if name in self._stdlib_names:
            return True
        prefix = name + "."
        return any(candidate.startswith(prefix) for candidate in self._stdlib_names)

    def _is_excluded(self, name: str) -> bool:
        return any(
            name == entry or name.startswith(entry + ".")
            for entry in self._excluded
        )

    @staticmethod
    def _is_hook_excluded(owner: str | None, target: str) -> bool:
        if not owner:
            return False
        return any(
            target == entry or target.startswith(entry + ".")
            for entry in HOOK_EXCLUDED_IMPORTS.get(owner, ())
        )

    def _prepare_configuration(self) -> None:
        for raw in self.exclude:
            name = raw.strip()
            if not name:
                continue
            if self._is_protected(name):
                self._warnings.append(
                    f"[build].exclude_stdlib entry {raw!r} is required for "
                    "Python startup and was ignored"
                )
                continue
            if (
                not self._stdlib_name_exists(name)
                and name.split(".", 1)[0]
                not in getattr(sys, "stdlib_module_names", frozenset())
            ):
                self._warnings.append(
                    f"[build].exclude_stdlib entry {raw!r} does not match any "
                    "module in the bundled Python standard library"
                )
            self._excluded.append(name)

        for raw in self.include:
            name = raw.strip()
            if not name:
                continue
            if not self._stdlib_name_exists(name):
                raise StdlibPruneError(
                    f"pywing.toml [build].include_stdlib entry {raw!r} does "
                    "not exist in the bundled Python standard library"
                )
            if self._is_excluded(name):
                self._warnings.append(
                    f"[build].include_stdlib entry {raw!r} is ignored because "
                    "[build].exclude_stdlib excludes it"
                )

    # -- module resolution ---------------------------------------------

    def _is_stdlib_path(self, path: Path) -> bool:
        resolved = path.resolve()
        roots = (self.layout.root, *self.layout.extension_dirs)
        return any(resolved.is_relative_to(root) for root in roots)

    def _resolve(self, name: str) -> _ResolvedModule | None:
        if name in self._resolve_cache:
            return self._resolve_cache[name]
        parts = tuple(part for part in name.split(".") if part)
        if not parts or any(not part.isidentifier() for part in parts):
            self._resolve_cache[name] = None
            return None

        result: _ResolvedModule | None = None
        for root in self.search_roots:
            base = root.joinpath(*parts)
            init_file = base / "__init__.py"
            if init_file.is_file():
                resolved_file = init_file.resolve()
                result = _ResolvedModule(
                    name=name,
                    kind="python",
                    path=resolved_file,
                    is_package=True,
                    is_stdlib=self._is_stdlib_path(resolved_file),
                )
                break
            module_file = base.with_suffix(".py")
            if module_file.is_file():
                resolved_file = module_file.resolve()
                result = _ResolvedModule(
                    name=name,
                    kind="python",
                    path=resolved_file,
                    is_package=False,
                    is_stdlib=self._is_stdlib_path(resolved_file),
                )
                break
            parent = base.parent
            if parent.is_dir():
                extension: Path | None = None
                try:
                    children = sorted(parent.iterdir())
                except OSError:
                    children = []
                for child in children:
                    if not child.is_file():
                        continue
                    if _extension_module_name(child.name) == parts[-1]:
                        extension = child.resolve()
                        break
                if extension is not None:
                    result = _ResolvedModule(
                        name=name,
                        kind="extension",
                        path=extension,
                        is_stdlib=self._is_stdlib_path(extension),
                    )
                    break
            if base.is_dir():
                result = _ResolvedModule(
                    name=name,
                    kind="namespace",
                    path=None,
                    is_package=True,
                    is_stdlib=self._is_stdlib_path(base),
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
            if self._is_excluded(prefix):
                continue
            if prefix in self._queued:
                continue
            self._queued.add(prefix)
            self._queue.append(prefix)

    def _package_submodules(self, package: str) -> list[str]:
        if package in self._package_submodule_cache:
            return self._package_submodule_cache[package]
        names: list[str] = []
        module = self._resolve(package)
        if (
            module is not None
            and module.kind == "python"
            and module.is_package
            and module.is_stdlib
            and module.path is not None
        ):
            package_dir = module.path.parent
            try:
                files = sorted(package_dir.rglob("*.py"))
            except OSError:
                files = []
            for path in files:
                if "__pycache__" in path.parts:
                    continue
                try:
                    rel = path.relative_to(package_dir)
                except ValueError:
                    continue
                parts = list(rel.with_suffix("").parts)
                if parts and parts[-1] == "__init__":
                    parts.pop()
                if parts:
                    names.append(package + "." + ".".join(parts))
        self._package_submodule_cache[package] = names
        return names

    def _implied_modules(self, name: str) -> list[str]:
        implied = list(IMPLIED_STDLIB_MODULES.get(name, ()))
        if name == "_elementtree":
            implied.append("pyexpat")
            implied.extend(self._package_submodules("xml.etree"))
        return implied

    def _apply_hooks(self, name: str) -> None:
        if name == "encodings":
            # encodings loads codecs dynamically by name (PyInstaller hook).
            for submodule in self._package_submodules("encodings"):
                self._enqueue(submodule)
        elif name == "sqlite3":
            for submodule in self._package_submodules("sqlite3"):
                if not submodule.startswith("sqlite3.test"):
                    self._enqueue(submodule)
        elif name == "shelve":
            # Mirrors PyInstaller's hook-shelve: backend is chosen at runtime.
            for submodule in ("dbm.ndbm", "dbm.dumb", "dbm.gnu"):
                self._enqueue(submodule)
        elif name == "sysconfig":
            # PyInstaller hook-sysconfig keeps the generated _sysconfigdata
            # module, which is loaded dynamically by name.
            for path in sorted(self.layout.root.glob("_sysconfigdata*.py")):
                self._enqueue(path.stem)

    # -- source scanning -----------------------------------------------

    def _is_user_source(self, path: Path) -> bool:
        if path in self.user_files:
            return True
        try:
            rel = path.relative_to(self.app_dir)
        except ValueError:
            return False
        return bool(rel.parts) and rel.parts[0] != "site-packages"

    def _record_nonliteral(self, path: Path, line: int, label: str) -> None:
        if not self._is_user_source(path):
            return
        self._nonliteral_dynamic.setdefault(path, []).append(line)

    def _scan_file(
        self,
        path: Path,
        *,
        module_name: str | None,
        is_package: bool,
        scan_main_guard: bool,
    ) -> None:
        resolved = path.resolve()
        if resolved in self._scanned_files:
            return
        self._scanned_files.add(resolved)
        if not resolved.is_file():
            return
        absolute, relative, dynamic_relative, nonliteral = _scan_python_file(
            resolved, scan_main_guard=scan_main_guard
        )
        for imported in absolute:
            if self._is_hook_excluded(module_name, imported):
                continue
            self._enqueue(imported)
        for level, rel_module, aliases in relative:
            for target in _resolve_relative_targets(
                module_name, is_package, level, rel_module, aliases
            ):
                if self._is_hook_excluded(module_name, target):
                    continue
                self._enqueue(target)
        for target, package, line in dynamic_relative:
            if package is not None:
                for resolved_target in _resolve_dynamic_relative(target, package):
                    if self._is_hook_excluded(module_name, resolved_target):
                        continue
                    self._enqueue(resolved_target)
            else:
                self._record_nonliteral(resolved, line, "import_module")
        for line, label in nonliteral:
            self._record_nonliteral(resolved, line, label)

    def _project_module_name(self, path: Path) -> str | None:
        resolved = path.resolve()
        for root in self.script_search_roots:
            try:
                rel = resolved.relative_to(root)
            except ValueError:
                continue
            parts = list(rel.with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts.pop()
            if not parts or any(not part.isidentifier() for part in parts):
                continue
            if rel.parts and rel.parts[0] == "site-packages":
                continue
            return ".".join(parts)
        return None

    def _drain(self) -> None:
        while self._queue:
            name = self._queue.popleft()
            module = self._resolve(name)
            if module is not None:
                if module.kind in {"python", "extension"} and module.path is not None:
                    if module.is_stdlib:
                        self._kept_files.add(module.path)
                        self._kept_module_names.add(name)
                    if module.kind == "python":
                        self._scan_file(
                            module.path,
                            module_name=name,
                            is_package=module.is_package,
                            scan_main_guard=False,
                        )
            for implied in self._implied_modules(name):
                self._enqueue(implied)
            self._apply_hooks(name)

    def _scan_project_sources(self) -> None:
        if not self.app_dir.is_dir():
            return
        try:
            files = sorted(self.app_dir.rglob("*.py"))
        except OSError:
            return
        for path in files:
            if "__pycache__" in path.parts:
                continue
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if resolved.is_relative_to(self.site_packages):
                continue
            if resolved in self._scanned_files:
                continue
            module_name = self._project_module_name(path)
            self._scan_file(
                path,
                module_name=module_name,
                is_package=path.name == "__init__.py",
                scan_main_guard=True,
            )

    # -- execution -----------------------------------------------------

    def _record_dynamic_warnings(self) -> None:
        for path in sorted(self._nonliteral_dynamic):
            lines = sorted(set(self._nonliteral_dynamic[path]))
            try:
                label = path.relative_to(self.app_dir).as_posix()
            except ValueError:
                label = path.name
            line_text = ", ".join(str(line) for line in lines)
            self._warnings.append(
                f"dynamic import in {label} (line {line_text}) could not be "
                "analyzed; add any standard-library modules it may load to "
                "[build].include_stdlib or set [build].prune_stdlib = false"
            )

    def _delete_unused(self) -> tuple[int, int]:
        kept = {path.resolve() for path in self._kept_files}
        removed_files = 0
        removed_bytes = 0
        extension_dirs = tuple(directory.resolve() for directory in self.layout.extension_dirs)

        def remove(path: Path) -> None:
            nonlocal removed_files, removed_bytes
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            try:
                path.unlink()
            except OSError:
                return
            removed_files += 1
            removed_bytes += size

        for path in sorted(self.layout.root.rglob("*")):
            if not path.is_file() or path.suffix != ".py":
                continue
            if "__pycache__" in path.parts:
                continue
            resolved = path.resolve()
            try:
                rel = resolved.relative_to(self.layout.root)
            except ValueError:
                continue
            if "site-packages" in rel.parts:
                continue
            if any(
                resolved.is_relative_to(extension_dir)
                for extension_dir in extension_dirs
            ):
                continue
            if resolved not in kept:
                remove(path)

        for directory in extension_dirs:
            if not directory.is_dir():
                continue
            for path in sorted(directory.rglob("*")):
                if not path.is_file():
                    continue
                if _extension_module_name(path.name) is None:
                    continue
                if path.resolve() not in kept:
                    remove(path)

        # Remove now-empty package directories, but never the stdlib root or
        # non-code/data directories that still contain files.
        directories = sorted(
            (path for path in self.layout.root.rglob("*") if path.is_dir()),
            key=lambda path: len(path.parts),
            reverse=True,
        )
        for directory in directories:
            if directory.name in {"site-packages"}:
                continue
            if any(
                directory.resolve() == extension_dir
                for extension_dir in extension_dirs
            ):
                continue
            try:
                directory.rmdir()
            except OSError:
                pass
        return removed_files, removed_bytes

    def run(self) -> StdlibPruneResult:
        try:
            self._prepare_configuration()

            for name in BASE_STDLIB_MODULES:
                self._enqueue(name)
            for name in self.include:
                name = name.strip()
                if not name:
                    continue
                self._enqueue(name)
                module = self._resolve(name)
                if (
                    module is not None
                    and module.kind == "python"
                    and module.is_package
                    and module.is_stdlib
                ):
                    for submodule in self._package_submodules(name):
                        self._enqueue(submodule)
            for module in self.seed_modules:
                self._enqueue(module)

            if self.entry_path is None or not self.entry_path.is_file():
                raise _ScanAbort("entry script not found")
            self._scan_file(
                self.entry_path,
                module_name=None,
                is_package=False,
                scan_main_guard=True,
            )
            if self.bootstrap_path is not None and self.bootstrap_path.is_file():
                self._scan_file(
                    self.bootstrap_path,
                    module_name=None,
                    is_package=False,
                    scan_main_guard=False,
                )
            for hook_path in self.runtime_hook_paths:
                if hook_path.is_file():
                    self._scan_file(
                        hook_path,
                        module_name=None,
                        is_package=False,
                        scan_main_guard=False,
                    )
            self._drain()

            # Scan all project Python files (app source, helper scripts, etc.)
            # so subprocess entry points and other local modules are covered.
            self._scan_project_sources()
            self._drain()
        except _ScanAbort as exc:
            warning = (
                f"standard-library pruning skipped: {exc}; the full "
                "standard library was kept"
            )
            self._record_dynamic_warnings()
            self._warnings.append(warning)
            return StdlibPruneResult(warnings=self._warnings)

        self._record_dynamic_warnings()
        removed_files, removed_bytes = self._delete_unused()
        return StdlibPruneResult(
            pruned=True,
            kept_modules=len(self._kept_module_names),
            removed_files=removed_files,
            removed_bytes=removed_bytes,
            warnings=self._warnings,
        )


def prune_runtime_stdlib(
    runtime_dir: Path,
    *,
    app_dir: Path,
    entry_path: Path | None,
    bootstrap_path: Path | None = None,
    runtime_hook_paths: Iterable[Path] = (),
    seed_modules: Iterable[str] = (),
    include: Iterable[str] = (),
    exclude: Iterable[str] = (),
    enabled: bool = True,
    log: LogFn | None = None,
) -> StdlibPruneResult:
    """Prune unused standard-library modules from a staged bundle runtime."""
    if not enabled:
        return StdlibPruneResult()

    layout = find_stdlib_layout(runtime_dir)
    if layout is None:
        warning = (
            "could not locate the Python standard library in the bundled "
            "runtime; skipping standard-library pruning"
        )
        say(log, f"[fast] warning: {warning}")
        return StdlibPruneResult(warnings=[warning])

    pruner = _StdlibPruner(
        layout,
        app_dir=app_dir,
        runtime_dir=runtime_dir,
        entry_path=entry_path,
        bootstrap_path=bootstrap_path,
        runtime_hook_paths=tuple(runtime_hook_paths),
        seed_modules=tuple(seed_modules),
        include=tuple(include),
        exclude=tuple(exclude),
        log=log,
    )
    result = pruner.run()
    for warning in result.warnings:
        say(log, f"[fast] warning: {warning}")
    if result.pruned:
        megabytes = result.removed_bytes / (1024 * 1024)
        say(
            log,
            f"[fast] pruned standard library: kept {result.kept_modules} "
            f"modules, removed {result.removed_files} files "
            f"({megabytes:.1f} MB)",
        )
    return result
