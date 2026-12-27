"""Locate or compile the native launcher used by fast bundles.

Packaged wheels ship CI-built launchers (PyInstaller-style bootloaders) under
``pywing/platforms/<os>/bin/``. ``pyw build`` prefers those binaries and only
compiles from ``native/launcher/main.cpp`` when a prebuilt is missing.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from pywing.project import FastBuildOptions, PywingProject

from .runtime import LogFn, cache_root, say
from .winapp import (
    default_windows_icon,
    render_resource_script,
    validate_windows_icon,
    windows_version_info,
)


def launcher_filename(project_name: str) -> str:
    return f"{project_name}.exe" if sys.platform == "win32" else project_name


def launcher_arch() -> str:
    """Normalize ``platform.machine()`` for prebuilt launcher filenames."""
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        return "x86_64"
    if machine in {"aarch64", "arm64"}:
        return "arm64"
    return machine


def _platforms_root() -> Path:
    return Path(__file__).resolve().parent.parent / "platforms"


def packaged_launcher_path() -> Path | None:
    """Return the packaged prebuilt launcher for this OS/arch, if present."""
    root = _platforms_root()
    if sys.platform == "win32":
        candidates = [root / "win" / "bin" / "pywing-launcher.exe"]
    elif sys.platform == "darwin":
        arch = launcher_arch()
        candidates = [
            root / "mac" / "bin" / f"pywing-launcher-{arch}",
            root / "mac" / "bin" / "pywing-launcher",
        ]
    elif sys.platform.startswith("linux"):
        arch = launcher_arch()
        candidates = [
            root / "linux" / "bin" / f"pywing-launcher-{arch}",
            root / "linux" / "bin" / "pywing-launcher",
        ]
    else:
        return None
    for path in candidates:
        if path.is_file():
            return path
    return None


def _repo_root() -> Path:
    # launcher.py → fastbuild/ → pywing/ → src/ → repo root (source checkouts).
    return Path(__file__).resolve().parents[3]


def _launcher_source() -> Path:
    return _repo_root() / "native" / "launcher" / "main.cpp"


def _force_compile() -> bool:
    return os.environ.get("PYWING_FORCE_COMPILE_LAUNCHER", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _resolve_override() -> Path | None:
    override = os.environ.get("PYWING_LAUNCHER_BIN")
    if not override:
        return None
    path = Path(override).expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"PYWING_LAUNCHER_BIN does not exist: {path}")
    return path


def _compile_unix_launcher(*, log: LogFn | None = None) -> Path:
    source = _launcher_source()
    if not source.is_file():
        raise RuntimeError(
            f"launcher source missing: {source}. "
            "Install a pywing wheel with prebuilt launchers, use a source "
            "checkout, or set PYWING_LAUNCHER_BIN."
        )
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    target_dir = cache_root() / "launchers" / f"{sys.platform}-{digest}"
    target = target_dir / "pywing-launcher"
    if target.is_file():
        return target
    if sys.platform == "darwin":
        compilers = [
            shutil.which("clang++"),
            shutil.which("g++"),
            shutil.which("c++"),
        ]
    else:
        compilers = [
            shutil.which("g++"),
            shutil.which("clang++"),
            shutil.which("c++"),
        ]
    compilers = [path for path in compilers if path]
    if not compilers:
        raise RuntimeError(
            "no prebuilt launcher found and no C++ compiler available "
            "(need clang++ or g++). Install a wheel that ships launchers, "
            "or set PYWING_LAUNCHER_BIN."
        )
    target_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for compiler in compilers:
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
        if result.returncode == 0 and target.is_file():
            break
        detail = (result.stderr or result.stdout or "").strip()
        errors.append(f"{compiler}: {detail or f'exit {result.returncode}'}")
    else:
        raise RuntimeError(
            "failed to compile launcher:\n" + "\n".join(errors)
        )
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    say(log, f"[fast] built launcher: {target}")
    return target


def build_launcher(*, log: LogFn | None = None) -> Path:
    """Locate (or compile) the tiny native launcher for this platform."""
    override = _resolve_override()
    if override is not None:
        return override

    if not _force_compile():
        prebuilt = packaged_launcher_path()
        if prebuilt is not None:
            say(log, f"[fast] using prebuilt launcher: {prebuilt}")
            return prebuilt

    if sys.platform != "win32":
        return _compile_unix_launcher(log=log)

    # Windows generic launcher: compile into the package tree (also used when
    # PYWING_FORCE_COMPILE_LAUNCHER is set and no prebuilt should be reused).
    repo_root = _repo_root()
    script = repo_root / "scripts" / "build_launcher.bat"
    target = _platforms_root() / "win" / "bin" / "pywing-launcher.exe"
    if script.is_file():
        result = subprocess.run(
            ["cmd", "/c", str(script), str(target)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "failed to build Windows launcher:\n"
                + (result.stderr or result.stdout)
            )
        if target.is_file():
            say(log, f"[fast] built launcher: {target}")
            return target
    raise RuntimeError(
        "Windows launcher is not available. Install a pywing wheel that ships "
        "prebuilt launchers, build native/launcher/main.cpp with "
        "scripts/build_launcher.bat, or set PYWING_LAUNCHER_BIN."
    )


def _compile_windows_launcher(
    target: Path,
    project: PywingProject,
    options: FastBuildOptions,
    *,
    log: LogFn | None = None,
) -> Path:
    """Compile an app-specific Windows launcher with icon/version resources."""
    repo_root = _repo_root()
    source = _launcher_source()
    if not source.is_file():
        raise RuntimeError(
            f"launcher source missing: {source}. "
            "Install a pywing wheel with prebuilt launchers, use a source "
            "checkout, or set PYWING_LAUNCHER_BIN."
        )
    script = repo_root / "scripts" / "build_launcher.bat"
    if not script.is_file():
        raise RuntimeError(f"Windows launcher build script missing: {script}")

    icon = validate_windows_icon(options)
    resource_icon = icon if icon is not None else default_windows_icon()
    if not resource_icon.is_file():
        resource_icon = None
    info = windows_version_info(project, options, launcher_name=target.name)
    rc_text = render_resource_script(info, resource_icon)
    digest = hashlib.sha256()
    digest.update(source.read_bytes())
    digest.update(b"\0")
    digest.update(rc_text.encode("utf-8"))
    if resource_icon is not None:
        digest.update(b"\0")
        digest.update(resource_icon.read_bytes())
    key = digest.hexdigest()[:16]
    cache_dir = cache_root() / "launchers"
    cached = cache_dir / f"windows-{key}.exe"
    if not cached.is_file():
        cache_dir.mkdir(parents=True, exist_ok=True)
        build_dir = Path(tempfile.mkdtemp(prefix=f".windows-{key}-", dir=cache_dir))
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


def build_windows_launcher(
    target: Path,
    project: PywingProject,
    options: FastBuildOptions,
    *,
    log: LogFn | None = None,
) -> Path:
    """Install the Windows app launcher, preferring a packaged prebuilt.

    Custom icon/version resources still require a local MSVC compile when the
    caller opts in via ``PYWING_FORCE_COMPILE_LAUNCHER`` or when no prebuilt is
    packaged. Otherwise the prebuilt binary is copied as-is so ``pyw build``
    needs no C++ toolchain by default.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    override = _resolve_override()
    if override is not None:
        shutil.copy2(override, target)
        return target

    icon = validate_windows_icon(options)
    want_resources = icon is not None or _force_compile()
    prebuilt = packaged_launcher_path()

    if want_resources:
        try:
            return _compile_windows_launcher(target, project, options, log=log)
        except RuntimeError as exc:
            if prebuilt is None:
                raise
            say(
                log,
                "[fast] launcher compile failed; using prebuilt without "
                f"custom resources ({exc})",
            )

    if prebuilt is not None and not _force_compile():
        say(log, f"[fast] using prebuilt launcher: {prebuilt}")
        shutil.copy2(prebuilt, target)
        return target

    # No packaged binary (or forced compile): embed version/icon via MSVC.
    return _compile_windows_launcher(target, project, options, log=log)
