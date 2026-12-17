"""Environment and project diagnostics for ``pyw doctor``."""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from pywing.project import PywingProject, find_project_root, load_project

Status = Literal["ok", "warn", "fail", "skip"]

# Evergreen WebView2 Runtime client GUID (Microsoft Edge WebView2 Runtime).
_WEBVIEW2_CLIENT_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


@dataclass(frozen=True)
class CheckResult:
    """One diagnostic line shown by ``pyw doctor``."""

    id: str
    name: str
    status: Status
    detail: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _run_version(argv: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    text = (completed.stdout or completed.stderr or "").strip()
    if not text:
        return None
    return text.splitlines()[0].strip()


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        try:
            sock.connect((host, port))
            return True
        except OSError:
            return False


def _python_check() -> CheckResult:
    version = (
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    if sys.version_info < (3, 12):
        return CheckResult(
            id="python",
            name="Python",
            status="fail",
            detail=f"{version} (pywing requires Python >= 3.12)",
            fix="Install Python 3.12+ from https://www.python.org/downloads/",
        )
    return CheckResult(
        id="python",
        name="Python",
        status="ok",
        detail=f"{version} ({sys.executable})",
    )


def _pip_check() -> CheckResult:
    """Ensure ``python -m pip`` (or ``pip`` on PATH) works for installs."""
    via_module = _run_version([sys.executable, "-m", "pip", "--version"])
    if via_module:
        return CheckResult(
            id="pip",
            name="pip",
            status="ok",
            detail=via_module,
        )
    path = shutil.which("pip") or shutil.which("pip3")
    if path is not None:
        version = _run_version([path, "--version"]) or "installed"
        return CheckResult(
            id="pip",
            name="pip",
            status="ok",
            detail=f"{version} ({path})",
        )
    return CheckResult(
        id="pip",
        name="pip",
        status="fail",
        detail="python -m pip is not available",
        fix=(
            "Install pip for this Python, e.g. "
            f'"{sys.executable}" -m ensurepip --upgrade'
        ),
    )


def _uv_check() -> CheckResult:
    """Optional helper — missing uv is fine; plain python/pip are enough."""
    path = shutil.which("uv")
    if path is None:
        return CheckResult(
            id="uv",
            name="uv",
            status="skip",
            detail="optional; not on PATH (python/pip are enough)",
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult(
        id="uv",
        name="uv",
        status="ok",
        detail=f"{version} ({path}) (optional)",
    )


def _node_check() -> CheckResult:
    path = shutil.which("node")
    if path is None:
        return CheckResult(
            id="node",
            name="Node.js",
            status="fail",
            detail="not found on PATH",
            fix="Install Node.js (includes npm): https://nodejs.org/",
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult(
        id="node",
        name="Node.js",
        status="ok",
        detail=f"{version} ({path})",
    )


def _npm_check() -> CheckResult:
    path = shutil.which("npm") or shutil.which("npm.cmd")
    if path is None:
        return CheckResult(
            id="npm",
            name="npm",
            status="fail",
            detail="not found on PATH",
            fix="Install Node.js (includes npm): https://nodejs.org/",
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult(
        id="npm",
        name="npm",
        status="ok",
        detail=f"v{version.lstrip('v')} ({path})",
    )


def _cxx_compiler_path() -> str | None:
    return shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")


def _launcher_source() -> Path:
    # doctor.py → pywing/ → src/ → repo root (source checkouts only).
    return Path(__file__).resolve().parents[2] / "native" / "launcher" / "main.cpp"


def _windows_prebuilt_launcher() -> Path:
    return (
        Path(__file__).resolve().parent
        / "platforms"
        / "win"
        / "bin"
        / "pywing-launcher.exe"
    )


def _fastbuild_check() -> CheckResult:
    """Confirm the built-in fastbuild packager is ready for ``pyw build``."""
    if importlib.util.find_spec("pywing.fastbuild") is None:
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="fail",
            detail="pywing.fastbuild is not importable",
            fix="Reinstall pywing: python -m pip install -U pywing",
        )
    if importlib.util.find_spec("packaging") is None:
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="fail",
            detail="packaging is required by fastbuild but not installed",
            fix="python -m pip install 'packaging>=24'",
        )

    override = os.environ.get("PYWING_LAUNCHER_BIN")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return CheckResult(
                id="fastbuild",
                name="fastbuild",
                status="ok",
                detail=f"ready (PYWING_LAUNCHER_BIN={path})",
            )
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="fail",
            detail=f"PYWING_LAUNCHER_BIN does not exist: {path}",
            fix="Point PYWING_LAUNCHER_BIN at a built launcher binary, or unset it",
        )

    if sys.platform == "win32":
        prebuilt = _windows_prebuilt_launcher()
        if prebuilt.is_file():
            return CheckResult(
                id="fastbuild",
                name="fastbuild",
                status="ok",
                detail=f"ready (prebuilt launcher {prebuilt.name})",
            )
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="fail",
            detail="Windows launcher binary missing",
            fix=(
                "Build native/launcher/main.cpp with scripts/build_launcher.bat "
                "(MSVC), or set PYWING_LAUNCHER_BIN"
            ),
        )

    compiler = _cxx_compiler_path()
    source = _launcher_source()
    if compiler and source.is_file():
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="ok",
            detail=f"ready ({Path(compiler).name}; launcher source present)",
        )
    if compiler and not source.is_file():
        # Wheel installs may omit native/; a pre-set launcher binary is then required.
        return CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="warn",
            detail=(
                f"C++ compiler found ({Path(compiler).name}) but launcher "
                "source is missing (typical of a wheel install)"
            ),
            fix=(
                "Install from a source checkout, or set PYWING_LAUNCHER_BIN "
                "to a prebuilt launcher"
            ),
        )
    fix = (
        "Install a C++ compiler (clang++ or g++), e.g. "
        "sudo apt install build-essential  or  sudo dnf install gcc-c++"
    )
    if shutil.which("apt-get") or Path("/etc/debian_version").is_file():
        fix = "sudo apt install build-essential"
    elif shutil.which("dnf") or Path("/etc/redhat-release").is_file():
        fix = "sudo dnf install gcc-c++"
    elif sys.platform == "darwin":
        fix = "xcode-select --install   # provides clang++"
    return CheckResult(
        id="fastbuild",
        name="fastbuild",
        status="fail",
        detail="no C++ compiler found (need clang++ or g++ for the launcher)",
        fix=fix,
    )


def _linux_pkg_hints() -> tuple[str, str]:
    """Return (apt hint, dnf hint) for GTK/WebKitGTK + PyGObject."""
    apt = "sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1"
    dnf = "sudo dnf install python3-gobject gtk3 webkit2gtk4.1"
    return apt, dnf


def _linux_install_hint(*, gi_missing: bool = False) -> str:
    apt, dnf = _linux_pkg_hints()
    if shutil.which("apt-get") or Path("/etc/debian_version").is_file():
        packages = apt
    elif shutil.which("dnf") or Path("/etc/redhat-release").is_file():
        packages = dnf
    else:
        packages = f"Debian/Ubuntu: {apt}\nFedora/RHEL: {dnf}"
    if not gi_missing:
        return packages
    # Distro PyGObject is often invisible inside a plain venv.
    venv_note = (
        "If packages are already installed but `import gi` still fails in a "
        "venv, recreate with system site packages, e.g. "
        "`python -m venv --system-site-packages .venv` "
        "(then reinstall deps with `python -m pip install -e .`)."
    )
    return f"{packages}\n{venv_note}"


def _linux_webview_check() -> CheckResult:
    try:
        import gi
    except ImportError:
        return CheckResult(
            id="linux-webview",
            name="Linux WebView (GTK/WebKitGTK)",
            status="fail",
            detail="PyGObject (gi) is not importable in this Python",
            fix=_linux_install_hint(gi_missing=True),
        )

    missing: list[str] = []
    try:
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
    except Exception as exc:  # noqa: BLE001 — typelib / version mismatch
        missing.append(f"Gtk 3.0 ({exc})")
    try:
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        missing.append(f"WebKit2 4.1 ({exc})")

    if missing:
        return CheckResult(
            id="linux-webview",
            name="Linux WebView (GTK/WebKitGTK)",
            status="fail",
            detail="missing typelibs: " + "; ".join(missing),
            fix=_linux_install_hint(),
        )
    return CheckResult(
        id="linux-webview",
        name="Linux WebView (GTK/WebKitGTK)",
        status="ok",
        detail="gi + Gtk 3.0 + WebKit2 4.1 available",
    )


def _windows_webview2_version() -> str | None:
    """Best-effort Evergreen WebView2 Runtime version from the registry."""
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return None

    subkey = rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT_GUID}"
    roots: list[tuple[Any, int]] = [
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_READ | getattr(winreg, "KEY_WOW64_32KEY", 0)),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)),
        (winreg.HKEY_CURRENT_USER, winreg.KEY_READ),
    ]
    for root, access in roots:
        try:
            with winreg.OpenKey(root, subkey, 0, access) as key:
                value, _ = winreg.QueryValueEx(key, "pv")
        except OSError:
            continue
        text = str(value or "").strip()
        if text and text not in {"0.0.0.0", "0"}:
            return text
    return None


def _windows_webview_check() -> CheckResult:
    version = _windows_webview2_version()
    if version:
        return CheckResult(
            id="windows-webview",
            name="WebView2 Runtime",
            status="ok",
            detail=f"Evergreen {version}",
        )
    return CheckResult(
        id="windows-webview",
        name="WebView2 Runtime",
        status="fail",
        detail="Evergreen Runtime not detected in the registry",
        fix=(
            "Install Microsoft Edge WebView2 Runtime (Evergreen):\n"
            "https://developer.microsoft.com/microsoft-edge/webview2/"
        ),
    )


def _macos_webview_check() -> CheckResult:
    try:
        import WebKit  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return CheckResult(
            id="macos-webview",
            name="macOS WebKit (PyObjC)",
            status="fail",
            detail="pyobjc WebKit framework is not importable",
            fix="python -m pip install 'pyobjc-framework-WebKit>=10'",
        )
    return CheckResult(
        id="macos-webview",
        name="macOS WebKit (PyObjC)",
        status="ok",
        detail="WebKit framework available",
    )


def _platform_webview_check() -> CheckResult:
    if sys.platform == "win32":
        return _windows_webview_check()
    if sys.platform == "darwin":
        return _macos_webview_check()
    if sys.platform.startswith("linux"):
        return _linux_webview_check()
    return CheckResult(
        id="platform-webview",
        name="Platform WebView",
        status="fail",
        detail=f"unsupported platform: {sys.platform}",
        fix="pywing supports Windows, macOS, and Linux",
    )


def _load_project_for_doctor(project_path: Path | None) -> tuple[PywingProject | None, CheckResult | None]:
    if project_path is not None:
        try:
            return load_project(project_path.resolve()), None
        except (FileNotFoundError, ValueError, OSError, TypeError) as exc:
            return None, CheckResult(
                id="project-toml",
                name="pywing.toml",
                status="fail",
                detail=str(exc),
                fix="Create an app with `pyw new <name>` or `pyw init`, or pass --path <app>",
            )

    root = find_project_root()
    if root is None:
        return None, CheckResult(
            id="project-toml",
            name="pywing.toml",
            status="skip",
            detail="no pywing.toml near cwd (toolchain checks only)",
            fix="cd into a pywing app, or pass --path <app>",
        )

    try:
        return load_project(root), None
    except (FileNotFoundError, ValueError, OSError, TypeError) as exc:
        return None, CheckResult(
            id="project-toml",
            name="pywing.toml",
            status="fail",
            detail=str(exc),
            fix="Fix pywing.toml, or recreate with `pyw init` / `pyw new`",
        )


def _project_checks(project: PywingProject) -> list[CheckResult]:
    checks: list[CheckResult] = [
        CheckResult(
            id="project-toml",
            name="pywing.toml",
            status="ok",
            detail=f"{project.root / 'pywing.toml'} ({project.name})",
        )
    ]

    if not project.entry.is_file():
        checks.append(
            CheckResult(
                id="project-entry",
                name="App entry",
                status="fail",
                detail=f"missing {project.entry}",
                fix="Set [app] entry in pywing.toml to an existing Python file",
            )
        )
    else:
        checks.append(
            CheckResult(
                id="project-entry",
                name="App entry",
                status="ok",
                detail=str(project.entry),
            )
        )

    package_json = project.root / "package.json"
    node_modules = project.root / "node_modules"
    if package_json.is_file():
        if node_modules.is_dir():
            checks.append(
                CheckResult(
                    id="npm-install",
                    name="npm install",
                    status="ok",
                    detail="node_modules present",
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="npm-install",
                    name="npm install",
                    status="fail",
                    detail="package.json found but node_modules is missing",
                    fix=f"cd {project.root} && npm install",
                )
            )
    elif project.uses_dev_server or project.before_build_command:
        checks.append(
            CheckResult(
                id="npm-install",
                name="npm install",
                status="warn",
                detail="no package.json (frontend commands configured)",
                fix="Add a package.json or clear before_dev_command / before_build_command",
            )
        )
    else:
        checks.append(
            CheckResult(
                id="npm-install",
                name="npm install",
                status="skip",
                detail="no package.json (static / no frontend build)",
            )
        )

    if project.dev_url and project.before_dev_command:
        host = project.dev_host
        port = project.dev_port
        if _port_open(host, port):
            checks.append(
                CheckResult(
                    id="dev-port",
                    name="dev_url port",
                    status="fail",
                    detail=(
                        f"{port} on {host} is already in use "
                        f"(expected {project.dev_url})"
                    ),
                    fix=(
                        "Stop the other process, or change [build] dev_url and "
                        "vite server.port to match"
                    ),
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="dev-port",
                    name="dev_url port",
                    status="ok",
                    detail=f"{port} on {host} is free ({project.dev_url})",
                )
            )
    elif project.dev_url:
        checks.append(
            CheckResult(
                id="dev-port",
                name="dev_url port",
                status="skip",
                detail=f"dev_url set ({project.dev_url}); no before_dev_command",
            )
        )
    else:
        checks.append(
            CheckResult(
                id="dev-port",
                name="dev_url port",
                status="skip",
                detail="no [build] dev_url configured",
            )
        )

    return checks


def _build_checks(project: PywingProject | None) -> list[CheckResult]:
    checks: list[CheckResult] = []

    fastbuild = _fastbuild_check()
    if project is None:
        # Outside a project: still surface fastbuild once under toolchain.
        return checks

    if fastbuild.status == "ok":
        checks.append(
            CheckResult(
                id="build-fastbuild",
                name="Build: fastbuild",
                status="ok",
                detail=fastbuild.detail,
            )
        )
    elif fastbuild.status == "warn":
        checks.append(
            CheckResult(
                id="build-fastbuild",
                name="Build: fastbuild",
                status="fail",
                detail=fastbuild.detail,
                fix=fastbuild.fix,
            )
        )
    else:
        checks.append(
            CheckResult(
                id="build-fastbuild",
                name="Build: fastbuild",
                status="fail",
                detail="fastbuild is required for `pyw build`",
                fix=fastbuild.fix or "Reinstall pywing: python -m pip install -U pywing",
            )
        )

    if project.before_build_command:
        if shutil.which("npm") or shutil.which("npm.cmd"):
            checks.append(
                CheckResult(
                    id="build-frontend",
                    name="Build: frontend command",
                    status="ok",
                    detail=project.before_build_command,
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="build-frontend",
                    name="Build: frontend command",
                    status="fail",
                    detail=f"configured ({project.before_build_command}) but npm is missing",
                    fix="Install Node.js (includes npm): https://nodejs.org/",
                )
            )
    else:
        if project.assets_ready:
            checks.append(
                CheckResult(
                    id="build-frontend",
                    name="Build: frontend assets",
                    status="ok",
                    detail=f"no before_build_command; {project.frontend_dist / 'index.html'} present",
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="build-frontend",
                    name="Build: frontend assets",
                    status="warn",
                    detail=(
                        f"no before_build_command and missing "
                        f"{project.frontend_dist / 'index.html'}"
                    ),
                    fix=(
                        "Set [build] before_build_command, or place a built "
                        "frontend under frontend_dist"
                    ),
                )
            )

    if sys.platform == "win32":
        native_dll = (
            Path(__file__).resolve().parent
            / "platforms"
            / "win"
            / "bin"
            / "pywing_native.dll"
        )
        if native_dll.is_file():
            checks.append(
                CheckResult(
                    id="build-native",
                    name="Build: native shim",
                    status="ok",
                    detail=str(native_dll),
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="build-native",
                    name="Build: native shim",
                    status="fail",
                    detail=f"missing {native_dll}",
                    fix="Build it with scripts/build_native.bat (MSVC + WebView2 SDK)",
                )
            )
    elif sys.platform.startswith("linux"):
        webview = _linux_webview_check()
        if webview.status == "ok":
            checks.append(
                CheckResult(
                    id="build-linux-runtime",
                    name="Build: Linux runtime deps",
                    status="ok",
                    detail="GTK 3 + WebKitGTK available (also required on target machines)",
                )
            )
        else:
            checks.append(
                CheckResult(
                    id="build-linux-runtime",
                    name="Build: Linux runtime deps",
                    status="fail",
                    detail=webview.detail,
                    fix=webview.fix,
                )
            )

    return checks


def run_doctor(project_path: Path | None = None) -> list[CheckResult]:
    """Run all diagnostics and return ordered check results."""
    results: list[CheckResult] = [
        _python_check(),
        _pip_check(),
        _uv_check(),
        _node_check(),
        _npm_check(),
        _fastbuild_check(),
        _platform_webview_check(),
    ]

    project, project_error = _load_project_for_doctor(project_path)
    if project_error is not None:
        results.append(project_error)
    if project is not None:
        results.extend(_project_checks(project))
        results.extend(_build_checks(project))

    return results


def summarize(results: list[CheckResult]) -> dict[str, int]:
    counts = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
    for item in results:
        counts[item.status] = counts.get(item.status, 0) + 1
    return counts


def format_report(results: list[CheckResult]) -> str:
    labels = {"ok": "ok  ", "warn": "warn", "fail": "fail", "skip": "skip"}
    lines: list[str] = [
        f"pywing doctor ({platform.system()} {platform.machine()}, "
        f"Python {platform.python_version()})",
        "",
    ]
    for item in results:
        tag = labels.get(item.status, item.status)
        lines.append(f"[{tag}] {item.name}: {item.detail}")
        if item.fix and item.status in {"fail", "warn"}:
            fix_lines = item.fix.splitlines() or [item.fix]
            lines.append(f"       Fix: {fix_lines[0]}")
            for extra in fix_lines[1:]:
                lines.append(f"            {extra}")
    counts = summarize(results)
    lines.append("")
    lines.append(
        "Summary: "
        f"{counts['ok']} ok, {counts['warn']} warn, "
        f"{counts['fail']} fail, {counts['skip']} skip"
    )
    if counts["fail"]:
        lines.append("Result: FAIL (see fixes above)")
    elif counts["warn"]:
        lines.append("Result: OK with warnings")
    else:
        lines.append("Result: OK")
    return "\n".join(lines)


def doctor_exit_code(results: list[CheckResult]) -> int:
    return 1 if any(item.status == "fail" for item in results) else 0


__all__ = [
    "CheckResult",
    "doctor_exit_code",
    "format_report",
    "run_doctor",
    "summarize",
]
