"""Compile bundled Python sources to sourceless ``.pyc`` files."""

from __future__ import annotations

import py_compile
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .runtime import LogFn, say


@dataclass(frozen=True)
class BytecodeStats:
    compiled_files: int = 0
    removed_source_bytes: int = 0
    removed_pycache_files: int = 0


def sourceless_path(source: Path) -> Path:
    """Return the legacy sourceless bytecode path for a source file."""
    return source.with_suffix(".pyc")


def compile_sourceless_file(
    source: Path,
    *,
    dfile: str | None = None,
    target: Path | None = None,
) -> Path:
    """Compile one source file to a sibling legacy ``.pyc`` and remove it.

    Uses unchecked hash-based invalidation for reproducible output and so the
    bytecode remains valid after the source file is removed.
    """
    source = source.resolve()
    target = target or sourceless_path(source)
    if target.resolve() == source:
        raise RuntimeError(f"bytecode target would overwrite source: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    filename = dfile if dfile is not None else source.name
    try:
        py_compile.compile(
            str(source),
            cfile=str(target),
            dfile=filename,
            doraise=True,
            optimize=0,
            invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
        )
    except py_compile.PyCompileError as exc:
        target.unlink(missing_ok=True)
        raise RuntimeError(
            f"failed to compile Python source to bytecode {source}: {exc}"
        ) from exc
    except OSError as exc:
        target.unlink(missing_ok=True)
        raise RuntimeError(
            f"failed to compile Python source to bytecode {source}: {exc}"
        ) from exc
    source.unlink()
    return target


def compile_sourceless_tree(
    root: Path,
    *,
    skip_dirs: Iterable[Path] = (),
    dfile_root: Path | None = None,
    log: LogFn | None = None,
) -> BytecodeStats:
    """Compile all ``.py`` files under *root* to sibling ``.pyc`` and strip sources."""
    root = root.resolve()
    if not root.is_dir():
        return BytecodeStats()
    dfile_base = (dfile_root or root).resolve()
    skipped = tuple(path.resolve() for path in skip_dirs)
    compiled = 0
    removed_source_bytes = 0
    removed_pycache_files = 0

    sources = sorted(
        path
        for path in root.rglob("*.py")
        if path.is_file()
        and "__pycache__" not in path.parts
        and not any(path.resolve().is_relative_to(entry) for entry in skipped)
    )
    for source in sources:
        resolved = source.resolve()
        try:
            dfile = resolved.relative_to(dfile_base).as_posix()
        except ValueError:
            dfile = source.name
        size = source.stat().st_size
        compile_sourceless_file(resolved, dfile=dfile)
        compiled += 1
        removed_source_bytes += size

    # Drop stale ``__pycache__`` directories left by build tools or wheels.
    for cache_dir in sorted(
        (path for path in root.rglob("__pycache__") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        if any(cache_dir.resolve().is_relative_to(entry) for entry in skipped):
            continue
        removed_pycache_files += sum(
            1 for child in cache_dir.rglob("*") if child.is_file()
        )
        shutil.rmtree(cache_dir, ignore_errors=True)

    if compiled or removed_pycache_files:
        say(
            log,
            f"[fast] compiled {compiled} Python files to bytecode "
            f"(removed {removed_source_bytes / (1024 * 1024):.1f} MB source, "
            f"{removed_pycache_files} cache files)",
        )
    return BytecodeStats(
        compiled_files=compiled,
        removed_source_bytes=removed_source_bytes,
        removed_pycache_files=removed_pycache_files,
    )
