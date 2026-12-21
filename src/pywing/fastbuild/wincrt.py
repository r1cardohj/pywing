"""Locate and bundle the Microsoft Visual C++ runtime for Windows apps.

``pywing_native.dll`` imports ``MSVCP140.dll``, ``VCRUNTIME140.dll``, and
``VCRUNTIME140_1.dll``. Those files are not inbox on a clean Windows install.
Packaged apps therefore ship app-local copies next to the native shim so ZIP
and installer users do not need a separate redistributable install.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

VC_RUNTIME_DLLS = (
    "msvcp140.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
)
VC_REDIST_URL = (
    "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist"
)
VC_REDIST_FIX = (
    "Install the Microsoft Visual C++ Redistributable for Visual Studio "
    f"2015-2022 (x64): {VC_REDIST_URL}"
)


def vc_runtime_search_dirs(
    extra: tuple[Path, ...] | list[Path] = (),
) -> list[Path]:
    """Return directories that may contain redistributable CRT DLLs."""
    dirs: list[Path] = []
    for path in extra:
        dirs.append(Path(path))
    system_root = Path(os.environ.get("SYSTEMROOT") or r"C:\Windows")
    dirs.append(system_root / "System32")
    dirs.append(Path(sys.executable).resolve().parent)
    unique: list[Path] = []
    seen: set[str] = set()
    for directory in dirs:
        key = str(directory).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(directory)
    return unique


def find_vc_runtime_dll(
    name: str,
    extra_dirs: tuple[Path, ...] | list[Path] = (),
) -> Path | None:
    """Return the first existing CRT DLL named *name*, if any."""
    for directory in vc_runtime_search_dirs(extra_dirs):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def missing_vc_runtime_dlls(
    extra_dirs: tuple[Path, ...] | list[Path] = (),
) -> list[str]:
    """Return CRT DLL names that cannot be located on this machine."""
    return [
        name
        for name in VC_RUNTIME_DLLS
        if find_vc_runtime_dll(name, extra_dirs) is None
    ]


def copy_windows_crt_dlls(
    destination: Path,
    extra_dirs: tuple[Path, ...] | list[Path] = (),
) -> list[Path]:
    """Copy required CRT DLLs into *destination* for app-local loading.

    Raises ``RuntimeError`` when a required DLL cannot be found. The build
    machine needs the Visual C++ redistributable (or Visual Studio) so
    fastbuild can ship those files with the app.
    """
    destination.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []
    missing: list[str] = []
    for name in VC_RUNTIME_DLLS:
        source = find_vc_runtime_dll(name, extra_dirs)
        if source is None:
            missing.append(name)
            continue
        target = destination / name
        shutil.copy2(source, target)
        copied.append(target)
    if missing:
        raise RuntimeError(
            "Windows CRT DLLs not found: "
            + ", ".join(missing)
            + ". "
            + VC_REDIST_FIX
            + ". The build machine needs these files so packaged apps can "
            "run on a clean PC."
        )
    return copied
