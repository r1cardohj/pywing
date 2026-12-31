"""Pure-stdlib native binary build-stamp and freshness helpers.

This module is loaded by build scripts via importlib without importing pywing,
so it must only depend on the Python standard library and never on pywing modules.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

STAMP_PREFIX = b"pywing-build:"
STAMP_HEADER_NAME = "pywing_build_stamp.h"
STAMP_MACRO = "PYWING_NATIVE_BUILD_STAMP"

_STAMP_CACHE: dict[tuple[str, int, int, str], tuple[bool, str]] = {}


def default_repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def watched_sources(repo: Path) -> list[Path]:
    files: set[Path] = set()
    for folder in ("native/include", "native/ui", "native/host"):
        directory = repo / folder
        if directory.is_dir():
            for path in directory.iterdir():
                if path.is_file() and path.suffix in (".h", ".cpp", ".mm"):
                    files.add(path)
    rel_paths = (
        "native/pywing_ui.cpp",
        "native/pywing_native.cpp",
        "src/pywing/ui/protocol.py",
    )
    for rel in rel_paths:
        path = repo / rel
        if path.is_file():
            files.add(path)
    return sorted(files, key=lambda p: p.relative_to(repo).as_posix())


def _hash_inputs(repo: Path) -> list[Path]:
    files = list(watched_sources(repo))
    for rel in (
        "scripts/build_host.bat",
        "scripts/build_native.bat",
        "scripts/build_host.sh",
        "scripts/build_native.sh",
        "scripts/write_build_stamp.py",
    ):
        path = repo / rel
        if path.is_file():
            files.append(path)
    return sorted(set(files), key=lambda p: p.relative_to(repo).as_posix())


def source_hash(repo: Path) -> str:
    digest = hashlib.sha256()
    for path in _hash_inputs(repo):
        rel = path.relative_to(repo).as_posix().encode("utf-8")
        # Normalize line endings so Windows (autocrlf=true) and POSIX checkouts
        # produce the exact same source hash for cross-OS CI binary verification.
        raw = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        file_hash = hashlib.sha256(raw).digest()
        digest.update(rel)
        digest.update(b"\0")
        digest.update(file_hash)
        digest.update(b"\0")
    return digest.hexdigest()


def build_stamp(repo: Path) -> str:
    return f"pywing-build:{source_hash(repo)}"


def build_stamp_header(repo: Path) -> str:
    return (
        "#pragma once\n"
        f'#define {STAMP_MACRO} "{build_stamp(repo)}"\n'
    )


def expected_stamp_bytes(repo: Path) -> bytes:
    return build_stamp(repo).encode("ascii")


def binary_stamp_status(binary: Path, repo: Path) -> tuple[bool, str]:
    if not watched_sources(repo):
        return True, "native source tree not present; stamp check skipped"
    if not binary.is_file():
        return False, f"missing native binary: {binary}"

    expected = expected_stamp_bytes(repo)
    try:
        stat = binary.stat()
    except OSError:
        return False, f"missing native binary: {binary}"
    key = (str(binary), stat.st_mtime_ns, stat.st_size, expected.decode("ascii"))
    cached = _STAMP_CACHE.get(key)
    if cached is not None:
        return cached

    data = binary.read_bytes()
    if expected in data:
        result = (True, "binary build stamp matches current native sources")
    elif b"pywing-build:" not in data:
        result = (
            False,
            f"{binary} has no build stamp (predates build stamping or built with an unstamped script)",
        )
    else:
        result = (
            False,
            f"{binary} was built from different native sources than this checkout",
        )
    if len(_STAMP_CACHE) > 32:
        _STAMP_CACHE.clear()
    _STAMP_CACHE[key] = result
    return result
