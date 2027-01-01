#!/usr/bin/env python3
"""Build and verify stamped prebuilt native binaries."""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

PLATFORM_DIRS = {"win32": "win", "darwin": "mac"}
PLATFORM_BINARIES = {
    "win32": ("pywing_host.exe", "pywing_native.dll"),
    "darwin": ("pywing_host", "pywing_native.dylib"),
}


def _freshness(repo: Path):
    module_path = repo / "src" / "pywing" / "host" / "native_freshness.py"
    spec = importlib.util.spec_from_file_location("pywing_native_freshness_cli", module_path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(cmd: list[str], cwd: Path) -> None:
    print("+ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(cwd), check=True)


def build_platform(repo: Path, platform: str) -> None:
    if platform == "win32":
        if sys.platform != "win32":
            raise SystemExit("building win32 prebuilt binaries requires Windows (use CI matrix runners)")
        sdk_header = (
            repo / "scripts" / "bench" / "native" / "sdk" / "pkg" / "build" / "native"
            / "include" / "WebView2.h"
        )
        if not sdk_header.is_file():
            # Expand-Archive -Force in this helper relies on PowerShell 7 (pwsh),
            # matching the CI default shell; Windows PowerShell 5.1 can fail here.
            ps = shutil.which("pwsh") or "powershell"
            _run(
                [ps, "-NoProfile", "-File", str(repo / "scripts" / "fetch_webview2_sdk.ps1")],
                repo,
            )
        _run(["cmd.exe", "/c", str(repo / "scripts" / "build_native.bat")], repo)
        _run(
            [
                "cmd.exe",
                "/c",
                str(repo / "scripts" / "build_host.bat"),
                str(repo / "src" / "pywing" / "platforms" / "win" / "bin" / "pywing_host.exe"),
            ],
            repo,
        )
        return

    if platform == "darwin":
        import platform as platform_mod

        if platform_mod.system() != "Darwin":
            raise SystemExit("building darwin prebuilt binaries requires macOS (use CI matrix runners)")
        _run(
            [
                "bash",
                str(repo / "scripts" / "build_host.sh"),
                str(repo / "src" / "pywing" / "platforms" / "mac" / "bin" / "pywing_host"),
            ],
            repo,
        )
        _run(["bash", str(repo / "scripts" / "build_native.sh")], repo)
        return

    raise SystemExit(f"unsupported platform {platform!r}")


def verify_platform(repo: Path, fresh: Any, platform: str) -> list[str]:
    errors: list[str] = []
    binary_dir = repo / "src" / "pywing" / "platforms" / PLATFORM_DIRS[platform] / "bin"
    for name in PLATFORM_BINARIES[platform]:
        binary = binary_dir / name
        ok, reason = fresh.binary_stamp_status(binary, repo)
        if ok:
            print(f"[ok] {platform}/{name}: {reason}")
        else:
            errors.append(f"[stale] {platform}/{name}: {reason}")
    return errors


def _check_protocol_constants(repo: Path) -> list[str]:
    import re

    py_text = (repo / "src" / "pywing" / "ui" / "protocol.py").read_text(encoding="utf-8")
    h_text = (repo / "native" / "include" / "pn_ui.h").read_text(encoding="utf-8")
    py_m = re.search(r"^PROTOCOL_VERSION\s*=\s*(\d+)", py_text, re.MULTILINE)
    h_m = re.search(r"^#define\s+PN_UI_PROTOCOL_VERSION\s+(\d+)", h_text, re.MULTILINE)
    if not py_m or not h_m or py_m.group(1) != h_m.group(1):
        py_v = py_m.group(1) if py_m else "missing"
        h_v = h_m.group(1) if h_m else "missing"
        return [
            f"[protocol] protocol.py PROTOCOL_VERSION={py_v} != pn_ui.h PN_UI_PROTOCOL_VERSION={h_v}"
        ]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    sub = parser.add_subparsers(dest="command", required=True)

    build_p = sub.add_parser("build", help="Build native host and native UI shim via official scripts")
    build_p.add_argument("--platform", choices=("win32", "darwin"), required=True)

    verify_p = sub.add_parser("verify", help="Verify committed prebuilt binaries carry current source stamps")
    verify_p.add_argument(
        "--platform", choices=("win32", "darwin", "all"), default="all"
    )
    args = parser.parse_args()

    repo = args.repo.resolve()
    fresh = _freshness(repo)
    if args.command == "build":
        build_platform(repo, args.platform)
        errors = verify_platform(repo, fresh, args.platform)
        if errors:
            for line in errors:
                print(line, file=sys.stderr)
            return 1
        print(f"[ok] freshly built {args.platform} binaries carry current source stamp")
        return 0

    platforms = ("win32", "darwin") if args.platform == "all" else (args.platform,)
    errors: list[str] = _check_protocol_constants(repo)
    for platform in platforms:
        errors.extend(verify_platform(repo, fresh, platform))
    if errors:
        for line in errors:
            print(line, file=sys.stderr)
        print(
            "Rebuild prebuilt binaries on each platform with "
            "`python scripts/native_prebuilt_check.py build --platform win32` / `darwin`, "
            "or run the .github/workflows/native-prebuilt.yml workflow_dispatch job with commit_prebuilt=true.",
            file=sys.stderr,
        )
        return 1
    print("[ok] all checked prebuilt native binaries match current native sources")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
