#!/usr/bin/env python3
"""Compile and run headless native UI engine tests with a mock renderer."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "native" / "build" / "engine-tests"
ENGINE_SRC = ROOT / "native" / "ui" / "ui_engine.cpp"
TEST_SRC = ROOT / "native" / "tests" / "ui_engine_test.cpp"
INCLUDE_DIRS = [ROOT / "native" / "include", ROOT / "native" / "ui"]


def run(command: list[str], cwd: Path = BUILD_DIR) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def run_windows() -> None:
    output = subprocess.check_output(
        [
            "powershell",
            "-NoProfile",
            "-File",
            str(ROOT / "scripts" / "find_vcvars.ps1"),
        ],
        text=True,
    ).strip()
    vcvars = Path(output)
    if not vcvars.is_file():
        raise SystemExit(f"vcvars64.bat not found: {vcvars}")

    includes = " ".join(f'/I"{path}"' for path in INCLUDE_DIRS)
    exe = BUILD_DIR / "ui_engine_tests.exe"
    script = BUILD_DIR / "run_tests.bat"
    script.write_text(
        "@echo off\n"
        f'call "{vcvars}" >nul\n'
        "if errorlevel 1 exit /b 1\n"
        f"cl /nologo /std:c++17 /O2 /EHsc /W3 {includes} "
        f'"{ENGINE_SRC}" "{TEST_SRC}" /Fe:"{exe}"\n'
        "if errorlevel 1 exit /b 1\n",
        encoding="utf-8",
    )
    run(["cmd.exe", "/c", str(script)])
    run([str(exe)])


def run_posix() -> None:
    compiler = (
        shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
    )
    if not compiler:
        raise SystemExit("No C++ compiler found (expected c++, clang++ or g++)")
    exe = BUILD_DIR / "ui_engine_tests"
    includes = [item for path in INCLUDE_DIRS for item in ("-I", str(path))]
    run(
        [
            compiler,
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            *includes,
            str(ENGINE_SRC),
            str(TEST_SRC),
            "-o",
            str(exe),
        ]
    )
    run([str(exe)])


def main() -> int:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            run_windows()
        else:
            run_posix()
    except subprocess.CalledProcessError as exc:
        return int(exc.returncode or 1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
