"""Opt-in sandboxed filesystem bridge plugin (experimental).

Disabled by default and default-deny: with no configured ``roots`` every command
is refused. Only text UTF-8 read/write, directory listing and bounded metadata
are exposed; there is no whole-disk access and no arbitrary command execution.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pywing.plugins.base import Plugin

DEFAULT_MAX_FILE_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_ENTRIES = 2000
_MAX_ALLOWED_ENTRIES = 100_000
_MTIME_TOLERANCE = 1e-3


def _clean_text(value: Any, label: str = "path") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _is_within(candidate: Path, root: Path) -> bool:
    target_norm = Path(os.path.normcase(str(candidate)))
    root_norm = Path(os.path.normcase(str(root)))
    return target_norm == root_norm or root_norm in target_norm.parents


def _is_same(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


class FsPlugin(Plugin):
    name = "fs"

    def __init__(
        self,
        roots: Sequence[str] | None = None,
        *,
        read: bool = True,
        write: bool = True,
        create_dirs: bool = True,
        delete: bool = False,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        max_entries: int = DEFAULT_MAX_ENTRIES,
    ) -> None:
        super().__init__()
        if isinstance(roots, (str, bytes)):
            raise TypeError("fs roots must be a list of directory paths, not a string")
        resolved_roots: list[Path] = []
        for raw in roots or ():
            raw_text = _clean_text(raw, "root")
            try:
                root_path = Path(raw_text).expanduser().resolve(strict=True)
            except OSError as exc:
                raise ValueError(f"fs root not found: {raw_text}") from exc
            if not root_path.is_dir():
                raise ValueError(f"fs root is not a directory: {root_path}")
            if not any(_is_same(root_path, existing) for existing in resolved_roots):
                resolved_roots.append(root_path)
        self._roots = resolved_roots
        self._read = bool(read)
        self._write = bool(write)
        self._create_dirs = bool(create_dirs)
        self._delete = bool(delete)
        self._max_file_bytes = int(max_file_bytes)
        if self._max_file_bytes < 1:
            raise ValueError("fs max_file_bytes must be at least 1")
        self._max_entries = min(max(int(max_entries), 1), _MAX_ALLOWED_ENTRIES)

    def commands(self) -> dict[str, Any]:
        return {
            "read_dir": self.read_dir,
            "exists": self.exists,
            "stat": self.stat,
            "read_text": self.read_text,
            "write_text": self.write_text,
            "mkdir": self.mkdir,
            "delete": self.delete,
        }

    @property
    def roots(self) -> list[str]:
        return [str(root) for root in self._roots]

    def _require(self, allowed: bool, capability: str) -> None:
        if not allowed:
            raise PermissionError(f"fs {capability} permission is disabled")

    def _resolve_contained(self, path: str) -> Path:
        raw = _clean_text(path)
        try:
            resolved = Path(raw).expanduser().resolve(strict=False)
        except OSError as exc:
            raise ValueError(f"invalid path: {raw}") from exc
        for root in self._roots:
            if _is_within(resolved, root):
                return resolved
        raise PermissionError(f"path is outside configured fs roots: {raw}")

    def _entry_info(self, child: Path) -> dict[str, Any] | None:
        try:
            resolved = child.resolve(strict=True)
        except OSError:
            return None
        if not any(_is_within(resolved, root) for root in self._roots):
            # Never expose metadata of symlink targets outside allowed roots.
            return None
        try:
            is_dir = child.is_dir()
            info = child.stat()
        except OSError:
            return None
        return {
            "name": child.name,
            "path": str(resolved),
            "is_dir": is_dir,
            "size": int(info.st_size),
            "mtime": float(info.st_mtime),
        }

    def read_dir(
        self,
        path: str,
        recursive: bool = False,
        max_entries: int | None = None,
    ) -> list[dict[str, Any]]:
        self._require(self._read, "read")
        directory = self._resolve_contained(path)
        if not directory.is_dir():
            raise ValueError(f"not a directory: {directory}")
        limit = self._max_entries
        if max_entries is not None:
            requested = int(max_entries)
            if requested < 1:
                raise ValueError("max_entries must be at least 1")
            limit = min(limit, requested)

        entries: list[dict[str, Any]] = []
        stack = [directory]
        while stack and len(entries) < limit:
            current = stack.pop()
            try:
                children = sorted(
                    current.iterdir(), key=lambda item: item.name.lower()
                )
            except OSError as exc:
                raise ValueError(f"cannot read directory: {exc}") from exc
            subdirs: list[Path] = []
            for child in children:
                if len(entries) >= limit:
                    break
                info = self._entry_info(child)
                if info is None:
                    continue
                entries.append(info)
                if (
                    recursive
                    and info["is_dir"]
                    and not child.is_symlink()
                ):
                    subdirs.append(child)
            stack.extend(reversed(subdirs))

        entries.sort(key=lambda item: str(item["path"]).lower())
        return entries

    def exists(self, path: str) -> bool:
        self._require(self._read, "read")
        target = self._resolve_contained(path)
        return target.exists()

    def stat(self, path: str) -> dict[str, Any]:
        self._require(self._read, "read")
        target = self._resolve_contained(path)
        if not target.exists():
            raise FileNotFoundError(f"path not found: {target}")
        info = target.stat()
        return {
            "path": str(target),
            "is_file": target.is_file(),
            "is_dir": target.is_dir(),
            "size": int(info.st_size),
            "mtime": float(info.st_mtime),
        }

    def read_text(self, path: str) -> dict[str, Any]:
        self._require(self._read, "read")
        target = self._resolve_contained(path)
        if not target.is_file():
            raise ValueError(f"not a regular file: {target}")
        size = target.stat().st_size
        if size > self._max_file_bytes:
            raise ValueError(
                f"file is too large ({size} bytes); limit is {self._max_file_bytes}"
            )
        raw = target.read_bytes()
        if b"\x00" in raw[:8192]:
            raise ValueError(f"binary files are not supported by read_text: {target.name}")
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"file is not valid UTF-8 text: {target.name}") from exc
        info = target.stat()
        return {
            "path": str(target),
            "name": target.name,
            "content": content,
            "size": len(raw),
            "mtime": float(info.st_mtime),
        }

    def write_text(
        self,
        path: str,
        content: str,
        expected_mtime: float | None = None,
        create_parents: bool = False,
    ) -> dict[str, Any]:
        self._require(self._write, "write")
        if not isinstance(content, str):
            raise ValueError("content must be a string")
        raw = content.encode("utf-8")
        if len(raw) > self._max_file_bytes:
            raise ValueError(
                f"content is too large ({len(raw)} bytes); limit is {self._max_file_bytes}"
            )
        target = self._resolve_contained(path)
        if target.is_dir():
            raise ValueError(f"path is a directory: {target}")
        if expected_mtime is not None:
            try:
                expected_value = float(expected_mtime)
            except (TypeError, ValueError) as exc:
                raise ValueError("expected_mtime must be a number") from exc
            if not target.exists():
                raise ValueError(
                    f"file changed on disk: target no longer exists ({target.name})"
                )
            if abs(target.stat().st_mtime - expected_value) > _MTIME_TOLERANCE:
                raise ValueError(
                    f"file changed on disk since expected_mtime ({target.name}); "
                    "re-read before overwriting"
                )
        if not target.parent.is_dir():
            if not create_parents:
                raise FileNotFoundError(f"parent directory does not exist: {target.parent}")
            self._require(self._create_dirs, "create_dirs")
            target.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_name = tempfile.mkstemp(
            dir=str(target.parent), prefix=".pywing-fs-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
            os.replace(tmp_name, target)
        except OSError as exc:
            raise ValueError(f"could not write file: {exc}") from exc
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        info = target.stat()
        return {
            "path": str(target),
            "size": len(raw),
            "mtime": float(info.st_mtime),
        }

    def mkdir(self, path: str, parents: bool = False) -> dict[str, Any]:
        self._require(self._create_dirs, "create_dirs")
        target = self._resolve_contained(path)
        if target.exists():
            raise ValueError(f"path already exists: {target}")
        try:
            target.mkdir(parents=bool(parents), exist_ok=False)
        except OSError as exc:
            raise ValueError(f"could not create directory: {exc}") from exc
        info = target.stat()
        return {
            "path": str(target),
            "is_file": False,
            "is_dir": True,
            "size": int(info.st_size),
            "mtime": float(info.st_mtime),
        }

    def delete(self, path: str, recursive: bool = False) -> dict[str, Any]:
        self._require(self._delete, "delete")
        target = self._resolve_contained(path)
        if any(_is_same(target, root) for root in self._roots):
            raise PermissionError("cannot delete a configured fs root")
        if not target.exists():
            raise FileNotFoundError(f"path not found: {target}")
        try:
            if target.is_dir():
                if recursive:
                    shutil.rmtree(target)
                else:
                    target.rmdir()
            else:
                target.unlink()
        except OSError as exc:
            raise ValueError(f"could not delete path: {exc}") from exc
        return {"path": str(target), "deleted": True}


def fs(
    roots: Sequence[str] | None = None,
    *,
    read: bool = True,
    write: bool = True,
    create_dirs: bool = True,
    delete: bool = False,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_entries: int = DEFAULT_MAX_ENTRIES,
) -> FsPlugin:
    """Create an opt-in sandboxed ``fs`` plugin instance (experimental)."""
    return FsPlugin(
        roots=roots,
        read=read,
        write=write,
        create_dirs=create_dirs,
        delete=delete,
        max_file_bytes=max_file_bytes,
        max_entries=max_entries,
    )
