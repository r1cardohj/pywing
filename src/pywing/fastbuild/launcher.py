"""Compile or locate the native launcher used by fast bundles."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from .runtime import LogFn, cache_root, say


def launcher_filename(project_name: str) -> str:
    return f"{project_name}.exe" if sys.platform == "win32" else project_name


def build_launcher(*, log: LogFn | None = None) -> Path:
    """Compile (or reuse) the tiny native launcher for this platform."""
    override = os.environ.get("PYWING_LAUNCHER_BIN")
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError(f"PYWING_LAUNCHER_BIN does not exist: {path}")
        return path

    repo_root = Path(__file__).resolve().parents[3]
    source = repo_root / "native" / "launcher" / "main.cpp"
    if sys.platform != "win32":
        if not source.is_file():
            raise RuntimeError(
                f"launcher source missing: {source}. "
                "Install pywing from a source checkout or set PYWING_LAUNCHER_BIN."
            )
        digest = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
        target_dir = cache_root() / "launchers" / f"{sys.platform}-{digest}"
        target = target_dir / "pywing-launcher"
        if target.is_file():
            return target
        compiler = (
            shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")
        )
        if not compiler:
            raise RuntimeError("no C++ compiler found (need clang++ or g++)")
        target_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            compiler,
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "-o",
            str(target),
            str(source),
        ]
        if sys.platform == "darwin":
            cmd.insert(1, "-mmacosx-version-min=11.0")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                "failed to compile launcher:\n" + (result.stderr or result.stdout)
            )
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        say(log, f"[fast] built launcher: {target}")
        return target

    prebuilt = (
        Path(__file__).resolve().parent.parent
        / "platforms"
        / "win"
        / "bin"
        / "pywing-launcher.exe"
    )
    if prebuilt.is_file():
        return prebuilt
    script = repo_root / "scripts" / "build_launcher.bat"
    if script.is_file():
        result = subprocess.run(
            ["cmd", "/c", str(script)], capture_output=True, text=True
        )
        if result.returncode != 0:
            raise RuntimeError(
                "failed to build Windows launcher:\n"
                + (result.stderr or result.stdout)
            )
        if prebuilt.is_file():
            say(log, f"[fast] built launcher: {prebuilt}")
            return prebuilt
    raise RuntimeError(
        "Windows launcher is not built yet. Build native/launcher/main.cpp with "
        "scripts/build_launcher.bat (or set PYWING_LAUNCHER_BIN)."
    )
