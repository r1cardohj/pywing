"""Read-only environment and project diagnostics for ``pyw doctor``."""

from __future__ import annotations

import importlib.util
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pywing.fastbuild.launcher import packaged_launcher_path
from pywing.fastbuild.runtime import (
    cache_root,
    runtime_python,
    runtime_python_series,
    runtime_triple,
)
from pywing.host import native_freshness
from pywing.host.launcher import host_exe_path
from pywing.platforms.capabilities import NotSupportedError
from pywing.plugins.config import (
    PluginCompatibilityError,
    PluginFactoryError,
    PluginNotFoundError,
    plugin_overview,
)
from pywing.project import ConfigError, PywingProject, find_project_root, load_project

Status = Literal["ok", "warn", "fail", "skip"]

_WEBVIEW2_CLIENT_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)\b(token|secret|password|passwd|api[_-]?key|credential)s?\b"
    r"(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)


def _redact_text(text: str) -> str:
    """Hide home-directory paths and common secret assignments in reports."""

    redacted = _SENSITIVE_ASSIGNMENT.sub(
        lambda match: f"{match.group(1)}{match.group(2)}<redacted>", text
    )
    home = Path.home()
    for candidate in {str(home), home.as_posix()}:
        if candidate and candidate not in {".", "/"}:
            redacted = redacted.replace(candidate, "~")
    return redacted


@dataclass(frozen=True)
class CheckResult:
    """One diagnostic result shown by ``pyw doctor``."""

    id: str
    name: str
    status: Status
    detail: str
    fix: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "detail": _redact_text(self.detail),
            "fix": _redact_text(self.fix) if self.fix is not None else None,
        }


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
    return text.splitlines()[0].strip() if text else None


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        try:
            sock.connect((host, port))
            return True
        except OSError:
            return False


def _platform_check() -> CheckResult:
    machine = platform.machine().lower()
    detail = f"{platform.system() or sys.platform} {machine or 'unknown'}"
    if sys.platform not in {"win32", "darwin"} and not sys.platform.startswith("linux"):
        return CheckResult(
            "platform",
            "OS / architecture",
            "fail",
            f"unsupported OS: {detail}",
            "Use Windows, macOS, or Linux (x86_64 or arm64).",
        )
    if machine not in {"x86_64", "amd64", "x64", "arm64", "aarch64"}:
        return CheckResult(
            "platform",
            "OS / architecture",
            "fail",
            f"unsupported CPU architecture: {detail}",
            "Use an x86_64 or arm64 environment for fastbuild.",
        )
    return CheckResult("platform", "OS / architecture", "ok", detail)


def _python_check() -> CheckResult:
    version = (
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    if sys.version_info < (3, 12):
        return CheckResult(
            "python",
            "Python",
            "fail",
            f"{version} (pywing requires Python >= 3.12)",
            "Install Python 3.12+ from https://www.python.org/downloads/.",
        )
    return CheckResult("python", "Python", "ok", f"{version} ({sys.executable})")


def _pip_check() -> CheckResult:
    via_module = _run_version([sys.executable, "-m", "pip", "--version"])
    if via_module:
        return CheckResult("pip", "pip", "ok", via_module)
    path = shutil.which("pip") or shutil.which("pip3")
    if path is not None:
        version = _run_version([path, "--version"]) or "installed"
        return CheckResult("pip", "pip", "ok", f"{version} ({path})")
    return CheckResult(
        "pip",
        "pip",
        "fail",
        "python -m pip is not available",
        f'Install pip with "{sys.executable}" -m ensurepip --upgrade.',
    )


def _uv_check() -> CheckResult:
    path = shutil.which("uv")
    if path is None:
        return CheckResult(
            "uv", "uv", "skip", "optional; not on PATH (python/pip are enough)"
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult("uv", "uv", "ok", f"{version} ({path}) (optional)")


def _node_check() -> CheckResult:
    path = shutil.which("node")
    if path is None:
        return CheckResult(
            "node",
            "Node.js",
            "fail",
            "not found on PATH",
            "Install Node.js (includes npm): https://nodejs.org/.",
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult("node", "Node.js", "ok", f"{version} ({path})")


def _npm_check() -> CheckResult:
    path = shutil.which("npm") or shutil.which("npm.cmd")
    if path is None:
        return CheckResult(
            "npm",
            "npm",
            "fail",
            "not found on PATH",
            "Install Node.js (includes npm): https://nodejs.org/.",
        )
    version = _run_version([path, "--version"]) or "installed"
    return CheckResult("npm", "npm", "ok", f"v{version.lstrip('v')} ({path})")


def _launcher_source() -> Path:
    return Path(__file__).resolve().parents[2] / "native" / "launcher" / "main.cpp"


def _cxx_compiler_path() -> str | None:
    return shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")


def _fastbuild_check() -> CheckResult:
    if importlib.util.find_spec("pywing.fastbuild") is None:
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "fail",
            "pywing.fastbuild is not importable",
            "Reinstall pywing: python -m pip install -U pywing",
        )
    if importlib.util.find_spec("packaging") is None:
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "fail",
            "packaging is required but not installed",
            "python -m pip install 'packaging>=24'",
        )

    override = os.environ.get("PYWING_LAUNCHER_BIN")
    if override:
        path = Path(override).expanduser()
        if path.is_file():
            return CheckResult(
                "fastbuild",
                "fastbuild / launcher",
                "ok",
                f"ready (PYWING_LAUNCHER_BIN={path})",
            )
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "fail",
            f"PYWING_LAUNCHER_BIN does not exist: {path}",
            "Point PYWING_LAUNCHER_BIN at a built launcher, or unset it.",
        )

    if sys.platform == "darwin":
        host = host_exe_path()
        if host.is_file():
            return CheckResult(
                "fastbuild",
                "fastbuild / C++ host",
                "ok",
                f"ready (C++ host: {host})",
            )
        script = Path(__file__).resolve().parents[2] / "scripts" / "build_host.sh"
        if script.is_file():
            return CheckResult(
                "fastbuild",
                "fastbuild / C++ host",
                "ok",
                f"ready (pywing_host built on demand via {script})",
            )
        return CheckResult(
            "fastbuild",
            "fastbuild / C++ host",
            "fail",
            f"pywing_host not found (expected at {host})",
            "Reinstall a pywing wheel with the macOS C++ host, or run scripts/build_host.sh in a source checkout.",
        )

    prebuilt = packaged_launcher_path()
    if prebuilt is not None:
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "ok",
            f"ready (prebuilt launcher: {prebuilt})",
        )

    source = _launcher_source()
    if not source.is_file():
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "fail",
            "no prebuilt launcher or launcher source found",
            "Reinstall a pywing wheel with prebuilt launchers, or set PYWING_LAUNCHER_BIN.",
        )

    if sys.platform == "win32":
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "warn",
            "prebuilt Windows launcher is missing; a local MSVC build is required",
            "Run scripts/build_launcher.bat in a Visual Studio developer prompt, or reinstall a wheel with launchers.",
        )

    compiler = _cxx_compiler_path()
    if compiler:
        return CheckResult(
            "fastbuild",
            "fastbuild / launcher",
            "ok",
            f"ready ({Path(compiler).name}; launcher source present)",
        )
    fix = "Install a C++ compiler (clang++ or g++), or set PYWING_LAUNCHER_BIN."
    if shutil.which("apt-get") or Path("/etc/debian_version").is_file():
        fix = "sudo apt install build-essential"
    elif shutil.which("dnf") or Path("/etc/redhat-release").is_file():
        fix = "sudo dnf install gcc-c++"
    elif sys.platform == "darwin":
        fix = "xcode-select --install   # provides clang++"
    return CheckResult(
        "fastbuild",
        "fastbuild / launcher",
        "fail",
        "no prebuilt launcher and no C++ compiler found",
        fix,
    )


def _cache_check() -> CheckResult:
    root = cache_root()
    probe = root
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    if not os.access(probe, os.W_OK):
        return CheckResult(
            "cache",
            "Build cache",
            "fail",
            f"cache location is not writable: {root}",
            "Choose a writable PYWING_CACHE_DIR, or fix the directory permissions.",
        )
    state = "ready" if root.is_dir() else "will be created on first build"
    return CheckResult("cache", "Build cache", "ok", f"{root} ({state})")


def _build_runtime_check() -> CheckResult:
    try:
        triple = runtime_triple()
    except RuntimeError as exc:
        return CheckResult(
            "build-runtime",
            "Build Python runtime",
            "fail",
            str(exc),
            "Use an x86_64 or arm64 environment on Windows, macOS, or Linux.",
        )
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    runtime_dir = cache_root() / "runtimes" / f"cpython-{minor}-{triple}"
    marker = runtime_dir / ".pywing-runtime"
    if marker.is_file() and runtime_python(runtime_dir).is_file():
        series = runtime_python_series(runtime_dir)
        version = ".".join(str(part) for part in series) if series else minor
        return CheckResult(
            "build-runtime",
            "Build Python runtime",
            "ok",
            f"cached CPython {version}: {runtime_dir}",
        )
    if runtime_dir.exists():
        return CheckResult(
            "build-runtime",
            "Build Python runtime",
            "fail",
            f"incomplete runtime cache: {runtime_dir}",
            "Remove the incomplete runtime directory and rerun pyw build to download it again.",
        )
    return CheckResult(
        "build-runtime",
        "Build Python runtime",
        "warn",
        f"CPython {minor} is not cached yet ({triple})",
        "Run pyw build once to download the standalone runtime; no action is needed before then.",
    )


def _linux_pkg_hints() -> tuple[str, str]:
    return (
        "sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1",
        "sudo dnf install python3-gobject gtk3 webkit2gtk4.1",
    )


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
    return (
        f"{packages}\nIf gi is still unavailable in a venv, recreate it with "
        "`python -m venv --system-site-packages .venv` and reinstall the project dependencies."
    )


def _linux_webview_check() -> CheckResult:
    try:
        import gi
    except ImportError:
        return CheckResult(
            "platform-webview",
            "Linux WebView (GTK/WebKitGTK)",
            "fail",
            "PyGObject (gi) is not importable in this Python",
            _linux_install_hint(gi_missing=True),
        )

    missing: list[str] = []
    try:
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
    except Exception as exc:  # noqa: BLE001 — missing typelib or version mismatch
        missing.append(f"Gtk 3.0 ({exc})")
    try:
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        missing.append(f"WebKit2 4.1 ({exc})")
    if missing:
        return CheckResult(
            "platform-webview",
            "Linux WebView (GTK/WebKitGTK)",
            "fail",
            "missing typelibs: " + "; ".join(missing),
            _linux_install_hint(),
        )
    return CheckResult(
        "platform-webview",
        "Linux WebView (GTK/WebKitGTK)",
        "ok",
        "gi + Gtk 3.0 + WebKit2 4.1 available",
    )


def _windows_webview2_version() -> str | None:
    try:
        import winreg
    except ImportError:
        return None
    subkey = rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_WEBVIEW2_CLIENT_GUID}"
    roots = [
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
            "platform-webview", "WebView2 Runtime", "ok", f"Evergreen {version}"
        )
    return CheckResult(
        "platform-webview",
        "WebView2 Runtime",
        "fail",
        "Evergreen Runtime not detected in the registry",
        "Install Microsoft Edge WebView2 Runtime: https://developer.microsoft.com/microsoft-edge/webview2/.",
    )


def _macos_webview_check() -> CheckResult:
    host = host_exe_path()
    native_dylib = (
        Path(__file__).resolve().parent
        / "platforms"
        / "mac"
        / "bin"
        / "pywing_native.dylib"
    )
    missing: list[str] = []
    if not host.is_file():
        missing.append(f"missing C++ host {host}")
    if not native_dylib.is_file():
        missing.append(f"missing {native_dylib}")
    if missing:
        return CheckResult(
            "platform-webview",
            "macOS C++ host / native library",
            "fail",
            "; ".join(missing),
            "Build with scripts/build_host.sh and scripts/build_native.sh in a source checkout, or reinstall a pywing wheel that bundles the macOS host and native library.",
        )
    return CheckResult(
        "platform-webview",
        "macOS C++ host / native library",
        "ok",
        f"C++ host ({host}) and pywing_native.dylib available",
    )


def _platform_webview_check() -> CheckResult:
    if sys.platform == "win32":
        return _windows_webview_check()
    if sys.platform == "darwin":
        return _macos_webview_check()
    if sys.platform.startswith("linux"):
        return _linux_webview_check()
    return CheckResult(
        "platform-webview",
        "Platform WebView",
        "fail",
        f"unsupported platform: {sys.platform}",
        "pywing supports Windows, macOS, and Linux.",
    )


def _project_warning(index: int, warning: Warning | str) -> CheckResult:
    return CheckResult(
        f"project-toml-warning-{index}",
        "pywing.toml warning",
        "warn",
        str(warning),
        "Remove the unknown field or correct its name.",
    )


def _load_project_for_doctor(
    project_path: Path | None,
) -> tuple[PywingProject | None, list[CheckResult]]:
    root = project_path.resolve() if project_path is not None else find_project_root()
    if root is None:
        return None, [
            CheckResult(
                "project-toml",
                "pywing.toml",
                "skip",
                "no pywing.toml near cwd (toolchain checks only)",
                "cd into a pywing app, or pass --path <app>.",
            )
        ]
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            project = load_project(root, require_entry=False)
    except ConfigError as exc:
        return None, [
            CheckResult(
                "project-toml",
                "pywing.toml",
                "fail",
                str(exc),
                exc.hint or "Fix pywing.toml, or recreate it with pyw init.",
            )
        ]
    except (FileNotFoundError, ValueError, OSError, TypeError) as exc:
        return None, [
            CheckResult(
                "project-toml",
                "pywing.toml",
                "fail",
                str(exc),
                "Create an app with pyw new <name> or pyw init, or fix the configuration.",
            )
        ]
    return project, [
        _project_warning(index, item.message) for index, item in enumerate(caught)
    ]


def _project_checks(project: PywingProject) -> list[CheckResult]:
    checks = [
        CheckResult(
            "project-toml",
            "pywing.toml",
            "ok",
            f"{project.root / 'pywing.toml'} ({project.name})",
        )
    ]
    entry_exists = project.entry.is_file() or project.entry.with_suffix(".pyc").is_file()
    checks.append(
        CheckResult(
            "project-entry",
            "App entry",
            "ok" if entry_exists else "fail",
            str(project.entry) if entry_exists else f"missing {project.entry}",
            None if entry_exists else "Set [app] entry in pywing.toml to an existing Python file.",
        )
    )

    package_json = project.root / "package.json"
    node_modules = project.root / "node_modules"
    if package_json.is_file():
        checks.append(
            CheckResult(
                "npm-install",
                "npm install",
                "ok" if node_modules.is_dir() else "fail",
                "node_modules present"
                if node_modules.is_dir()
                else "package.json found but node_modules is missing",
                None if node_modules.is_dir() else f"cd {project.root} && npm install",
            )
        )
    elif project.uses_dev_server or project.before_build_command:
        checks.append(
            CheckResult(
                "npm-install",
                "npm install",
                "warn",
                "no package.json (frontend commands configured)",
                "Add a package.json or clear before_dev_command / before_build_command.",
            )
        )
    else:
        checks.append(
            CheckResult("npm-install", "npm install", "skip", "no package.json")
        )

    if project.dev_url and project.before_dev_command:
        busy = _port_open(project.dev_host, project.dev_port)
        checks.append(
            CheckResult(
                "dev-port",
                "dev_url port",
                "fail" if busy else "ok",
                f"{project.dev_host}:{project.dev_port} is "
                f"{'already in use' if busy else 'free'} ({project.dev_url})",
                "Stop the other process, or change [build] dev_url and vite server.port to match."
                if busy
                else None,
            )
        )
    else:
        checks.append(
            CheckResult(
                "dev-port",
                "dev_url port",
                "skip",
                f"dev_url set ({project.dev_url}); no before_dev_command"
                if project.dev_url
                else "no [build] dev_url configured",
            )
        )
    return checks


def _plugin_fix(exc: Exception) -> str:
    if isinstance(exc, PluginNotFoundError):
        return "Install the plugin package, choose a built-in plugin, or configure a valid factory."
    if isinstance(exc, PluginCompatibilityError):
        return "Install a plugin version compatible with this pywing release, or change the pywing version."
    if isinstance(exc, PluginFactoryError):
        return "Check the factory module and attribute, then reinstall the plugin if its module is missing."
    if isinstance(exc, NotSupportedError):
        return "Disable the plugin on this platform or choose a plugin that supports it."
    return "Fix the plugin entry in pywing.toml; use true, false, or a table of valid options."


def _plugin_checks(project: PywingProject) -> list[CheckResult]:
    if not project.plugins:
        return [CheckResult("plugins", "Plugins", "skip", "no plugins configured")]
    checks: list[CheckResult] = []
    for name, value in project.plugins.items():
        safe_id = re.sub(r"[^a-zA-Z0-9_.-]+", "-", name)
        check_id = f"plugin-{safe_id}"
        try:
            rows = plugin_overview({name: value})
            row = next(item for item in rows if item["name"] == name)
        except Exception as exc:  # noqa: BLE001 — diagnostics must report every category
            checks.append(
                CheckResult(
                    check_id,
                    f"Plugin: {name}",
                    "fail",
                    str(exc),
                    _plugin_fix(exc),
                )
            )
            continue
        if not row["enabled"]:
            checks.append(CheckResult(check_id, f"Plugin: {name}", "skip", "disabled"))
            continue
        checks.append(
            CheckResult(
                check_id,
                f"Plugin: {name}",
                "ok",
                f"resolved via {row['resolution']} ({row['module']})",
            )
        )
    return checks


def _native_stamp_checks() -> list[CheckResult]:
    repo = native_freshness.default_repo_root()
    if sys.platform not in {"win32", "darwin"}:
        return []
    if not native_freshness.watched_sources(repo):
        return []

    platform = "win32" if sys.platform == "win32" else "darwin"
    rebuild_cmd = f"python scripts/native_prebuilt_check.py build --platform {platform}"

    host_exe = host_exe_path()
    host_ok, host_reason = native_freshness.binary_stamp_status(host_exe, repo)
    host_check = CheckResult(
        "native-host-freshness",
        "Build: native host freshness",
        "ok" if host_ok else "warn",
        f"{host_reason} ({host_exe})",
        None if host_ok else f"pyw dev auto-rebuilds the local host; or run: {rebuild_cmd}",
    )

    plat_dir = "win" if platform == "win32" else "mac"
    plat_bin = Path(__file__).resolve().parent / "platforms" / plat_dir / "bin"
    names = ("pywing_host.exe", "pywing_native.dll") if platform == "win32" else ("pywing_host", "pywing_native.dylib")
    reasons: list[str] = []
    all_ok = True
    for name in names:
        ok, reason = native_freshness.binary_stamp_status(plat_bin / name, repo)
        if not ok:
            all_ok = False
            reasons.append(f"{name}: {reason}")
    prebuilt_check = CheckResult(
        "native-prebuilt-freshness",
        "Build: prebuilt native binaries",
        "ok" if all_ok else "warn",
        "Packaged native host and UI shim match current sources"
        if all_ok
        else "; ".join(reasons),
        None if all_ok else f"Rebuild prebuilt native binaries with: {rebuild_cmd}",
    )
    return [host_check, prebuilt_check]


def _build_checks(project: PywingProject, fastbuild: CheckResult) -> list[CheckResult]:
    checks = [
        CheckResult(
            "build-fastbuild",
            "Build: fastbuild",
            fastbuild.status,
            fastbuild.detail,
            fastbuild.fix,
        )
    ]
    if project.is_native_ui:
        checks.append(
            CheckResult(
                "build-frontend",
                "Build: frontend",
                "ok",
                "native UI app; frontend build not required",
            )
        )
    elif project.before_build_command:
        npm = shutil.which("npm") or shutil.which("npm.cmd")
        checks.append(
            CheckResult(
                "build-frontend",
                "Build: frontend command",
                "ok" if npm else "fail",
                project.before_build_command
                if npm
                else f"configured ({project.before_build_command}) but npm is missing",
                None if npm else "Install Node.js (includes npm): https://nodejs.org/.",
            )
        )
    elif project.assets_ready:
        checks.append(
            CheckResult(
                "build-frontend",
                "Build: frontend assets",
                "ok",
                f"{project.frontend_dist / 'index.html'} present",
            )
        )
    else:
        checks.append(
            CheckResult(
                "build-frontend",
                "Build: frontend assets",
                "warn",
                f"missing {project.frontend_dist / 'index.html'}",
                "Set [build] before_build_command, or place a built frontend under frontend_dist.",
            )
        )

    if sys.platform == "win32":
        native_dll = (
            Path(__file__).resolve().parent / "platforms" / "win" / "bin" / "pywing_native.dll"
        )
        checks.append(
            CheckResult(
                "build-native",
                "Build: native shim",
                "ok" if native_dll.is_file() else "fail",
                str(native_dll) if native_dll.is_file() else f"missing {native_dll}",
                None
                if native_dll.is_file()
                else "Reinstall a pywing wheel with the native shim, or build it with scripts/build_native.bat.",
            )
        )
    elif sys.platform == "darwin" and project.is_native_ui:
        native_dylib = (
            Path(__file__).resolve().parent
            / "platforms"
            / "mac"
            / "bin"
            / "pywing_native.dylib"
        )
        checks.append(
            CheckResult(
                "build-native",
                "Build: native UI (Metal)",
                "ok" if native_dylib.is_file() else "fail",
                str(native_dylib) if native_dylib.is_file() else f"missing {native_dylib}",
                None
                if native_dylib.is_file()
                else "Reinstall a pywing wheel with the native UI library, or build it with scripts/build_native.sh.",
            )
        )
    elif sys.platform.startswith("linux") and not project.is_native_ui:
        webview = _linux_webview_check()
        checks.append(
            CheckResult(
                "build-linux-runtime",
                "Build: Linux runtime deps",
                webview.status,
                webview.detail,
                webview.fix,
            )
        )
    if project.is_native_ui or sys.platform == "win32":
        checks.extend(_native_stamp_checks())
    return checks


def run_doctor(project_path: Path | None = None) -> list[CheckResult]:
    """Run all diagnostics without installing packages or changing project files."""

    fastbuild = _fastbuild_check()
    results = [
        _platform_check(),
        _python_check(),
        _pip_check(),
        _uv_check(),
        _node_check(),
        _npm_check(),
        fastbuild,
        _cache_check(),
        _build_runtime_check(),
        _platform_webview_check(),
    ]
    project, project_results = _load_project_for_doctor(project_path)
    if project is not None and project.is_native_ui:
        results = [
            item
            for item in results
            if item.id not in {"node", "npm", "platform-webview"}
        ]
    results.extend(project_results)
    if project is not None:
        results.extend(_project_checks(project))
        results.extend(_plugin_checks(project))
        results.extend(_build_checks(project, fastbuild))
    return results


def summarize(results: list[CheckResult]) -> dict[str, int]:
    counts = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
    for item in results:
        counts[item.status] += 1
    return counts


def format_report(results: list[CheckResult]) -> str:
    labels = {"ok": "ok  ", "warn": "warn", "fail": "fail", "skip": "skip"}
    lines = [
        f"pywing doctor ({platform.system()} {platform.machine()}, Python {platform.python_version()})",
        "",
    ]
    for item in results:
        data = item.to_dict()
        lines.append(f"[{labels[item.status]}] {item.name}: {data['detail']}")
        if data["fix"] and item.status in {"fail", "warn"}:
            fix_lines = data["fix"].splitlines()
            lines.append(f"       Fix: {fix_lines[0]}")
            lines.extend(f"            {line}" for line in fix_lines[1:])
    counts = summarize(results)
    lines.extend(
        [
            "",
            f"Summary: {counts['ok']} ok, {counts['warn']} warn, "
            f"{counts['fail']} fail, {counts['skip']} skip",
            "Result: FAIL (see fixes above)"
            if counts["fail"]
            else "Result: OK with warnings"
            if counts["warn"]
            else "Result: OK",
        ]
    )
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
