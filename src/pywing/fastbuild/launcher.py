"""Compile or locate the native launcher used by fast bundles."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from pywing.project import FastBuildOptions, PywingProject

from .runtime import LogFn, cache_root, say
from .winapp import render_resource_script, validate_windows_icon, windows_version_info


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


def build_windows_launcher(
    target: Path,
    project: PywingProject,
    options: FastBuildOptions,
    *,
    log: LogFn | None = None,
) -> Path:
    """Compile (or reuse) an app-specific Windows launcher with icon/version."""
    override = os.environ.get("PYWING_LAUNCHER_BIN")
    target.parent.mkdir(parents=True, exist_ok=True)
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError(f"PYWING_LAUNCHER_BIN does not exist: {path}")
        shutil.copy2(path, target)
        return target

    repo_root = Path(__file__).resolve().parents[3]
    source = repo_root / "native" / "launcher" / "main.cpp"
    if not source.is_file():
        raise RuntimeError(
            f"launcher source missing: {source}. "
            "Install pywing from a source checkout or set PYWING_LAUNCHER_BIN."
        )
    script = repo_root / "scripts" / "build_launcher.bat"
    if not script.is_file():
        raise RuntimeError(f"Windows launcher build script missing: {script}")

    icon = validate_windows_icon(options)
    info = windows_version_info(project, options, launcher_name=target.name)
    rc_text = render_resource_script(info, icon)
    digest = hashlib.sha256()
    digest.update(source.read_bytes())
    digest.update(b"\0")
    digest.update(rc_text.encode("utf-8"))
    if icon is not None:
        digest.update(b"\0")
        digest.update(icon.read_bytes())
    key = digest.hexdigest()[:16]
    cache_dir = cache_root() / "launchers"
    cached = cache_dir / f"windows-{key}.exe"
    if not cached.is_file():
        cache_dir.mkdir(parents=True, exist_ok=True)
        build_dir = Path(
            tempfile.mkdtemp(prefix=f".windows-{key}-", dir=cache_dir)
        )
        try:
            rc_path = build_dir / "launcher.rc"
            rc_path.write_text(rc_text, encoding="utf-8-sig", newline="\n")
            result = subprocess.run(
                [
                    "cmd",
                    "/c",
                    str(script),
                    str(cached),
                    str(rc_path),
                    str(build_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0 or not cached.is_file():
                if cached.is_file():
                    cached.unlink()
                detail = (result.stderr or result.stdout or "").strip()
                message = "failed to build Windows launcher"
                if detail:
                    message += f":\n{detail}"
                raise RuntimeError(message)
        finally:
            shutil.rmtree(build_dir, ignore_errors=True)
        say(log, f"[fast] built launcher: {cached}")
    shutil.copy2(cached, target)
    return target
