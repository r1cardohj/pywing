"""End-to-end smoke test for a real ``pyw build`` fastbuild bundle.

Creates a small application that uses:

* a declared third-party dependency from an isolated fixture site,
* a dependency discovered through a literal ``importlib.import_module()`` call,
* package data read through ``importlib.resources`` and the native sqlite3
  extension loaded from the bundled runtime,
* a plugin package discovered through ``pywing.plugins`` entry points,
* a transitive dependency required only by that plugin,
* standard-library modules imported by the dependency/plugin but not directly
  by the app entry script (exercising static dependency and stdlib pruning).

An unreferenced distribution must stay out of the bundle. The bundle is built
with the real CLI, launched through the native launcher with a sanitized
environment, rebuilt after relocating the runtime cache, and finally launched
again after both the bundle and source tree have been moved. Each app run writes
a JSON report that this script validates.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_dist(
    site: Path,
    dist_name: str,
    *,
    version: str = "1.0",
    files: dict[str, str],
    top_level: list[str],
    requires: tuple[str, ...] = (),
    entry_points: str | None = None,
) -> None:
    written: list[str] = []
    for relative, content in files.items():
        path = site / relative
        _write_file(path, content)
        written.append(Path(relative).as_posix())

    dist_info_name = f"{dist_name.replace('-', '_')}-{version}.dist-info"
    dist_info = site / dist_info_name
    metadata_lines = [
        "Metadata-Version: 2.1",
        f"Name: {dist_name}",
        f"Version: {version}",
    ]
    metadata_lines.extend(f"Requires-Dist: {requirement}" for requirement in requires)
    _write_file(dist_info / "METADATA", "\n".join(metadata_lines) + "\n")
    _write_file(dist_info / "top_level.txt", "\n".join(top_level) + "\n")
    written.extend(
        [
            f"{dist_info_name}/METADATA",
            f"{dist_info_name}/top_level.txt",
        ]
    )
    if entry_points is not None:
        _write_file(dist_info / "entry_points.txt", entry_points)
        written.append(f"{dist_info_name}/entry_points.txt")
    record_lines = [f"{path},," for path in written]
    record_lines.append(f"{dist_info_name}/RECORD,,")
    _write_file(dist_info / "RECORD", "\n".join(record_lines) + "\n")


def _create_project(work_dir: Path) -> tuple[Path, Path]:
    fixture_site = work_dir / "fixture-site"
    project_dir = work_dir / "app"

    _write_dist(
        fixture_site,
        "smoke-dep",
        files={
            "smoke_dep/__init__.py": (
                "from .helpers import parse_subject, sqlite_roundtrip, "
                "write_report, xml_roundtrip\n"
                '__version__ = "1.0"\n'
            ),
            "smoke_dep/helpers.py": (
                "import email.parser\n"
                "import json\n"
                "import sqlite3\n"
                "import xml.etree.ElementTree as ET\n"
                "from pathlib import Path\n"
                "\n"
                "def parse_subject(raw):\n"
                "    return email.parser.Parser().parsestr(raw)['Subject']\n"
                "\n"
                "def sqlite_roundtrip():\n"
                "    with sqlite3.connect(':memory:') as connection:\n"
                "        connection.execute('create table t (value text)')\n"
                "        connection.execute('insert into t values (?)', ('ok',))\n"
                "        return connection.execute('select value from t').fetchone()[0]\n"
                "\n"
                "def xml_roundtrip():\n"
                "    root = ET.fromstring('<root><value>ok</value></root>')\n"
                "    return root.findtext('value')\n"
                "\n"
                "def write_report(path, payload):\n"
                "    Path(path).write_text(\n"
                "        json.dumps(payload, sort_keys=True), encoding='utf-8'\n"
                "    )\n"
            ),
        },
        top_level=["smoke_dep"],
    )

    _write_dist(
        fixture_site,
        "smoke-dynamic-dep",
        files={
            "smoke_dynamic_dep/__init__.py": "",
            "smoke_dynamic_dep/payload.py": (
                "from importlib import resources\n"
                'MARKER = "dynamic-import"\n'
                "def read_message():\n"
                "    return (\n"
                '        resources.files("smoke_dynamic_dep")\n'
                '        .joinpath("data/message.txt")\n'
                '        .read_text(encoding="utf-8")\n'
                "        .strip()\n"
                "    )\n"
            ),
            "smoke_dynamic_dep/data/message.txt": "dynamic-data\n",
        },
        top_level=["smoke_dynamic_dep"],
    )

    _write_dist(
        fixture_site,
        "smoke-unused-dep",
        files={"smoke_unused/__init__.py": 'MARKER = "unused"\n'},
        top_level=["smoke_unused"],
    )

    _write_dist(
        fixture_site,
        "smoke-plugin-dep",
        files={"smoke_plugin_dep/__init__.py": 'MARKER = "plugin-dep"\n'},
        top_level=["smoke_plugin_dep"],
    )

    _write_dist(
        fixture_site,
        "pywing-plugin-smoke",
        files={
            "pywing_plugin_smoke/__init__.py": (
                "import base64\n"
                "\n"
                "import smoke_plugin_dep\n"
                "from pywing.plugins.base import Plugin\n"
                "\n"
                "class SmokePlugin(Plugin):\n"
                '    name = "smoke"\n'
                "\n"
                "    def ping(self):\n"
                "        encoded = base64.b64encode(b'pong').decode('ascii')\n"
                "        return f'{encoded}:{smoke_plugin_dep.MARKER}'\n"
                "\n"
                "def create():\n"
                "    return SmokePlugin()\n"
            ),
        },
        top_level=["pywing_plugin_smoke"],
        requires=("smoke-plugin-dep>=1.0", "pywing>=0.0.6,<0.2"),
        entry_points="[pywing.plugins]\nsmoke = pywing_plugin_smoke:create\n",
    )

    _write_file(
        project_dir / "pyproject.toml",
        "[project]\n"
        'name = "fastbuild-smoke"\n'
        'version = "0.0.1"\n'
        'requires-python = ">=3.12"\n'
        'dependencies = ["smoke-dep"]\n',
    )
    _write_file(
        project_dir / "pywing.toml",
        "[app]\n"
        'name = "fastbuild-smoke"\n'
        'entry = "src-pywing/main.py"\n'
        'title = "Fastbuild Smoke"\n'
        "\n"
        "[build]\n"
        'frontend_dist = "src"\n'
        'artifact_name = "smoke-fast"\n'
        'publisher = "Smoke Publisher"\n'
        'icon = "assets/App.ico"\n'
        "prune_stdlib = true\n"
        "\n"
        "[plugins]\n"
        "smoke = true\n",
    )
    icon_source = REPO_ROOT / "examples" / "window-demo" / "src" / "icon.ico"
    icon_path = project_dir / "assets" / "App.ico"
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    icon_path.write_bytes(icon_source.read_bytes())
    _write_file(project_dir / "src" / "index.html", "<!doctype html><h1>smoke</h1>\n")
    _write_file(
        project_dir / "src-pywing" / "main.py",
        "from __future__ import annotations\n"
        "\n"
        "import importlib\n"
        "import sys\n"
        "from pathlib import Path\n"
        "\n"
        "import smoke_dep\n"
        "from pywing.plugins.config import load_configured_plugins\n"
        "from pywing.project import load_project\n"
        "\n"
        "dynamic = importlib.import_module('smoke_dynamic_dep.payload')\n"
        "\n"
        "def main():\n"
        "    report_path = Path(sys.argv[1]).resolve()\n"
        "    project = load_project(Path.cwd())\n"
        "    plugins = load_configured_plugins(project.plugins)\n"
        "    plugin = next(item for item in plugins if item.name == 'smoke')\n"
        "    report = {\n"
        "        'frozen': bool(getattr(sys, 'pywing_frozen', False)),\n"
        "        'dep_version': smoke_dep.__version__,\n"
        "        'email_subject': smoke_dep.parse_subject(\n"
        "            'Subject: pong\\r\\n\\r\\nbody'\n"
        "        ),\n"
        "        'sqlite': smoke_dep.sqlite_roundtrip(),\n"
        "        'xml': smoke_dep.xml_roundtrip(),\n"
        "        'dynamic_marker': dynamic.MARKER,\n"
        "        'package_data': dynamic.read_message(),\n"
        "        'plugin_names': [item.name for item in plugins],\n"
        "        'plugin_ping': plugin.ping(),\n"
        "        'smoke_dep_file': str(Path(smoke_dep.__file__).resolve()),\n"
        "        'plugin_file': str(\n"
        "            Path(sys.modules['pywing_plugin_smoke'].__file__).resolve()\n"
        "        ),\n"
        "        'dynamic_dep_file': str(\n"
        "            Path(sys.modules['smoke_dynamic_dep.payload'].__file__).resolve()\n"
        "        ),\n"
        "        'sqlite_native_file': str(\n"
        "            Path(sys.modules['_sqlite3'].__file__).resolve()\n"
        "        ),\n"
        "    }\n"
        "    smoke_dep.write_report(report_path, report)\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    main()\n",
    )
    return fixture_site, project_dir


def _run(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float = 180.0,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd),
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
    )


def _display_output(completed: subprocess.CompletedProcess[str]) -> str:
    output = (completed.stdout or "") + (completed.stderr or "")
    return output.strip() or "<no output>"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pywing fastbuild smoke ") as temp:
        work_dir = Path(temp).resolve()
        fixture_site, project_dir = _create_project(work_dir)
        report_path = work_dir / "report.json"

        build_env = os.environ.copy()
        existing_pythonpath = build_env.get("PYTHONPATH")
        build_env["PYTHONPATH"] = (
            str(fixture_site)
            if not existing_pythonpath
            else str(fixture_site) + os.pathsep + existing_pythonpath
        )
        build_cmd = [
            sys.executable,
            "-m",
            "pywing.cli",
            "build",
            "--path",
            str(project_dir),
            "--skip-frontend",
            "--no-sign",
            "--console",
        ]
        print("building smoke bundle:", " ".join(build_cmd), flush=True)
        build = _run(build_cmd, cwd=REPO_ROOT, env=build_env, timeout=600.0)
        if build.stdout:
            print(build.stdout, end="")
        if build.stderr:
            print(build.stderr, end="", file=sys.stderr)
        if build.returncode != 0:
            raise SystemExit(
                f"fast build failed with exit code {build.returncode}\n"
                + _display_output(build)
            )

        bundle = project_dir / "dist" / "smoke-fast"
        if not bundle.is_dir():
            raise SystemExit(f"bundle directory not found: {bundle}")
        if "pruned standard library:" not in build.stdout:
            raise SystemExit("expected fast build to run standard-library pruning")
        if "standard-library pruning skipped" in build.stdout:
            raise SystemExit("standard-library pruning unexpectedly fell back")

        manifest = json.loads(
            (bundle / "build-manifest.json").read_text(encoding="utf-8")
        )
        package_names = {package["name"] for package in manifest["packages"]}
        expected_packages = {
            "packaging",
            "smoke-dep",
            "smoke-dynamic-dep",
            "smoke-plugin-dep",
            "pywing-plugin-smoke",
        }
        missing_packages = sorted(expected_packages - package_names)
        if missing_packages:
            raise SystemExit(
                "bundle manifest is missing packages: "
                + ", ".join(missing_packages)
            )
        if "smoke-unused-dep" in package_names:
            raise SystemExit("unreferenced smoke-unused-dep was bundled")
        package_reasons = {
            package["name"]: package["reasons"]
            for package in manifest["packages"]
        }
        if not any(
            "imported by src-pywing/main.py" in reason
            for reason in package_reasons["smoke-dynamic-dep"]
        ):
            raise SystemExit(
                "dynamic dependency is missing its import provenance: "
                f"{package_reasons['smoke-dynamic-dep']}"
            )
        if not any(
            "plugin module" in reason
            for reason in package_reasons["pywing-plugin-smoke"]
        ):
            raise SystemExit("plugin dependency is missing its plugin provenance")
        site_packages = bundle / "app" / "site-packages"
        for relative in (
            "packaging/requirements.pyc",
            "smoke_dep/helpers.pyc",
            "smoke_dynamic_dep/payload.pyc",
            "smoke_dynamic_dep/data/message.txt",
            "smoke_plugin_dep/__init__.pyc",
            "pywing_plugin_smoke/__init__.pyc",
            "pywing_plugin_smoke-1.0.dist-info/entry_points.txt",
        ):
            if not (site_packages / relative).is_file():
                raise SystemExit(f"bundled file missing: {relative}")
        if list(site_packages.glob("smoke_unused*")):
            raise SystemExit("unreferenced smoke_unused module or metadata was bundled")
        if any((bundle / "app").rglob("*.py")):
            raise SystemExit("bytecode-only bundle still contains .py sources")
        if not (bundle / "bootstrap.pyc").is_file():
            raise SystemExit("bundled bootstrap.pyc not found")

        launcher = bundle / (
            "fastbuild-smoke.exe" if sys.platform == "win32" else "fastbuild-smoke"
        )
        if not launcher.is_file():
            raise SystemExit(f"native launcher not found: {launcher}")

        # Do not let the build/test environment or fixture site satisfy imports
        # that should come from the bundle itself.
        launch_env = _clean_launch_env(work_dir / "launcher-trace.txt")
        print("launching bundle:", launcher, flush=True)
        launched = _launch_bundle(
            launcher,
            report_path,
            cwd=work_dir,
            trace_path=work_dir / "launcher-trace.txt",
        )
        if launched.returncode != 0:
            diagnostic = _diagnose_launch_failure(
                bundle, report_path, launch_env
            )
            raise SystemExit(
                f"bundle launcher failed with exit code {launched.returncode}\n"
                f"launcher output:\n{_display_output(launched)}\n"
                f"direct bootstrap diagnostic:\n{diagnostic}\n"
                f"{_dependency_trace(bundle)}"
            )
        if not report_path.is_file():
            diagnostic = _diagnose_launch_failure(
                bundle, report_path, launch_env
            )
            raise SystemExit(
                "bundle exited successfully but did not write the report\n"
                f"launcher output:\n{_display_output(launched)}\n"
                f"direct bootstrap diagnostic:\n{diagnostic}\n"
                f"{_dependency_trace(bundle)}"
            )

        expected = {
            "frozen": True,
            "dep_version": "1.0",
            "email_subject": "pong",
            "sqlite": "ok",
            "xml": "ok",
            "dynamic_marker": "dynamic-import",
            "package_data": "dynamic-data",
            "plugin_names": ["smoke"],
            "plugin_ping": "cG9uZw==:plugin-dep",
        }
        _validate_report(
            report_path,
            expected=expected,
            site_packages=site_packages,
            bundle=bundle,
        )

        if sys.platform == "win32":
            _verify_windows_packaging(
                work_dir=work_dir,
                project_dir=project_dir,
                build_env=build_env,
                expected=expected,
            )

        _verify_relocated_cache_and_bundle(
            work_dir=work_dir,
            project_dir=project_dir,
            fixture_site=fixture_site,
            build_cmd=build_cmd,
            build_env=build_env,
            bundle=bundle,
            expected=expected,
        )

        print("fast bundle smoke test passed:", report_path.parent, flush=True)
        return 0


def _clean_launch_env(trace_path: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONSTARTUP",
        "PYWING_DEV",
        "PYWING_DEV_URL",
        "PYWING_PROJECT_ROOT",
        "PYWING_RESOURCES_DIR",
        "PYWING_CACHE_DIR",
        "PYWING_LAUNCHER_TRACE",
    ):
        env.pop(key, None)
    if trace_path is not None:
        env["PYWING_LAUNCHER_TRACE"] = str(trace_path)
    return env


def _launch_bundle(
    launcher: Path,
    report_path: Path,
    *,
    cwd: Path,
    trace_path: Path,
    timeout: float = 120.0,
) -> subprocess.CompletedProcess[str]:
    trace_path.unlink(missing_ok=True)
    try:
        return _run(
            [str(launcher), str(report_path)],
            cwd=cwd,
            env=_clean_launch_env(trace_path),
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        trace = ""
        if trace_path.is_file():
            trace = trace_path.read_text(encoding="utf-8", errors="replace")
        output = ((exc.stdout or "") + (exc.stderr or "")).strip()
        raise SystemExit(
            f"bundle launcher timed out after {timeout:.0f}s: {launcher}\n"
            f"launcher output:\n{output or '<no output>'}\n"
            f"launcher trace:\n{trace.strip() or '<no trace>'}"
        ) from exc


def _dependency_trace(bundle: Path) -> str:
    """Render package provenance from the manifest for failure diagnostics."""
    manifest_path = bundle / "build-manifest.json"
    if not manifest_path.is_file():
        return f"dependency trace unavailable; manifest not found: {manifest_path}"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return f"dependency trace unavailable; could not read manifest: {exc}"
    lines = ["dependency trace:"]
    for package in manifest.get("packages", []):
        reasons = ", ".join(package.get("reasons", [])) or "no recorded reason"
        lines.append(
            f"  {package.get('name')} {package.get('version')}: {reasons}"
        )
    warnings = manifest.get("warnings", [])
    if warnings:
        lines.append("dependency warnings:")
        lines.extend(f"  {warning}" for warning in warnings)
    return "\n".join(lines)


def _assert_report_path(raw_path: object, root: Path, label: str) -> None:
    if not isinstance(raw_path, str):
        raise SystemExit(f"bundle report missing path: {label}")
    resolved = Path(raw_path).resolve()
    try:
        Path(os.path.normcase(str(resolved))).relative_to(
            Path(os.path.normcase(str(root.resolve())))
        )
    except ValueError:
        raise SystemExit(
            f"bundle loaded {label} from outside {root}: {resolved}"
        ) from None


def _validate_report(
    report_path: Path,
    *,
    expected: dict[str, object],
    site_packages: Path,
    bundle: Path,
) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    mismatches = {
        key: {"expected": value, "actual": report.get(key)}
        for key, value in expected.items()
        if report.get(key) != value
    }
    if mismatches:
        raise SystemExit(
            f"bundle report mismatch: {mismatches}\n{_dependency_trace(bundle)}"
        )
    for key in ("smoke_dep_file", "dynamic_dep_file", "plugin_file"):
        _assert_report_path(report.get(key), site_packages, key)
    native = report.get("sqlite_native_file")
    if not isinstance(native, str) or not native.endswith((".pyd", ".so")):
        raise SystemExit(f"sqlite3 did not load a native extension: {native!r}")
    _assert_report_path(native, bundle / "runtime", "sqlite_native_file")


def _verify_relocated_cache_and_bundle(
    *,
    work_dir: Path,
    project_dir: Path,
    fixture_site: Path,
    build_cmd: list[str],
    build_env: dict[str, str],
    bundle: Path,
    expected: dict[str, object],
) -> None:
    """Rebuild from a relocated cache, then run after hiding all source trees."""
    from pywing.fastbuild.runtime import cache_root, runtime_triple

    initial_cache = Path(
        build_env.get("PYWING_CACHE_DIR") or cache_root()
    ).expanduser().resolve()
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    runtime_name = f"cpython-{minor}-{runtime_triple()}"
    source_runtime = initial_cache / "runtimes" / runtime_name
    if not source_runtime.is_dir():
        raise SystemExit(f"built runtime not found in its cache: {source_runtime}")

    relocated_cache = (work_dir / "relocated-cache").resolve()
    relocated_runtime = relocated_cache / "runtimes" / runtime_name
    relocated_runtime.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_runtime, relocated_runtime, symlinks=True)

    relocated_env = build_env.copy()
    relocated_env["PYWING_CACHE_DIR"] = str(relocated_cache)
    print("rebuilding with relocated runtime cache:", relocated_cache, flush=True)
    rebuilt = _run(build_cmd, cwd=REPO_ROOT, env=relocated_env, timeout=600.0)
    if rebuilt.stdout:
        print(rebuilt.stdout, end="")
    if rebuilt.stderr:
        print(rebuilt.stderr, end="", file=sys.stderr)
    if rebuilt.returncode != 0:
        raise SystemExit(
            "build with relocated runtime cache failed with exit code "
            f"{rebuilt.returncode}\n{_display_output(rebuilt)}"
        )
    if (
        "using cached runtime:" not in rebuilt.stdout
        or str(relocated_cache) not in rebuilt.stdout
        or "downloading Python" in rebuilt.stdout
    ):
        raise SystemExit(
            "rebuild did not reuse the relocated runtime cache\n"
            + _display_output(rebuilt)
        )

    external_dir = work_dir / "external-run"
    external_dir.mkdir()
    external_bundle = external_dir / bundle.name
    shutil.move(str(bundle), str(external_bundle))
    project_dir.rename(work_dir / "app-source-unavailable")
    fixture_site.rename(work_dir / "fixture-site-unavailable")
    assert not project_dir.exists()
    assert not fixture_site.exists()

    launcher = external_bundle / (
        "fastbuild-smoke.exe" if sys.platform == "win32" else "fastbuild-smoke"
    )
    report_path = work_dir / "report-relocated.json"
    trace_path = work_dir / "launcher-trace-relocated.txt"
    launch_env = _clean_launch_env(trace_path)
    print("launching relocated bundle without source trees:", launcher, flush=True)
    launched = _launch_bundle(
        launcher,
        report_path,
        cwd=external_dir,
        trace_path=trace_path,
    )
    if launched.returncode != 0 or not report_path.is_file():
        diagnostic = _diagnose_launch_failure(
            external_bundle, report_path, launch_env
        )
        raise SystemExit(
            "relocated bundle failed after source trees were hidden\n"
            f"launcher exit code: {launched.returncode}\n"
            f"launcher output:\n{_display_output(launched)}\n"
            f"direct bootstrap diagnostic:\n{diagnostic}\n"
            f"{_dependency_trace(external_bundle)}"
        )
    _validate_report(
        report_path,
        expected=expected,
        site_packages=external_bundle / "app" / "site-packages",
        bundle=external_bundle,
    )
    print("relocated cache and source-independent bundle verified", flush=True)


def _windows_version_info(path: Path) -> dict[str, object]:
    env = os.environ.copy()
    env["PYWING_SMOKE_EXE"] = str(path)
    command = (
        "$v=(Get-Item -LiteralPath $env:PYWING_SMOKE_EXE).VersionInfo; "
        "[pscustomobject]@{ProductName=$v.ProductName; "
        "FileDescription=$v.FileDescription; FileVersion=$v.FileVersion; "
        "CompanyName=$v.CompanyName; InternalName=$v.InternalName; "
        "OriginalFilename=$v.OriginalFilename} | ConvertTo-Json -Compress"
    )
    completed = _run(
        ["powershell", "-NoProfile", "-Command", command],
        cwd=REPO_ROOT,
        env=env,
        timeout=60.0,
    )
    if completed.returncode != 0:
        raise SystemExit(
            f"failed to read version info for {path}\n"
            + _display_output(completed)
        )
    output = (completed.stdout or "").strip()
    if not output:
        raise SystemExit(f"empty version info output for {path}")
    info = json.loads(output.splitlines()[-1])
    return {
        key: value.strip() if isinstance(value, str) else value
        for key, value in info.items()
    }


def _verify_windows_packaging(
    *,
    work_dir: Path,
    project_dir: Path,
    build_env: dict[str, str],
    expected: dict[str, object],
) -> None:
    dist = project_dir / "dist"
    exe = dist / "smoke-fast" / "fastbuild-smoke.exe"
    info = _windows_version_info(exe)
    expected_info = {
        "ProductName": "Fastbuild Smoke",
        "FileDescription": "Fastbuild Smoke",
        "FileVersion": "0.0.1",
        "CompanyName": "Smoke Publisher",
        "InternalName": "fastbuild-smoke",
        "OriginalFilename": "fastbuild-smoke.exe",
    }
    mismatches = {
        key: {"expected": value, "actual": info.get(key)}
        for key, value in expected_info.items()
        if info.get(key) != value
    }
    if mismatches:
        raise SystemExit(f"launcher version info mismatch: {mismatches}")

    zip_cmd = [
        sys.executable,
        "-m",
        "pywing.cli",
        "build",
        "--path",
        str(project_dir),
        "--skip-frontend",
        "--no-sign",
        "--console",
        "--bundle",
        "zip",
    ]
    print("building Windows zip bundle:", " ".join(zip_cmd), flush=True)
    zip_build = _run(zip_cmd, cwd=REPO_ROOT, env=build_env, timeout=600.0)
    if zip_build.stdout:
        print(zip_build.stdout, end="")
    if zip_build.stderr:
        print(zip_build.stderr, end="", file=sys.stderr)
    if zip_build.returncode != 0:
        raise SystemExit(
            f"zip build failed with exit code {zip_build.returncode}\n"
            + _display_output(zip_build)
        )
    zip_path = dist / "smoke-fast.zip"
    if not zip_path.is_file():
        raise SystemExit(f"zip artifact not found: {zip_path}")
    extract_dir = work_dir / "zip-extract"
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        archive.extractall(extract_dir)
    if "smoke-fast/fastbuild-smoke.exe" not in names:
        raise SystemExit("zip archive is missing the launcher executable")
    if "smoke-fast/build-manifest.json" not in names:
        raise SystemExit("zip archive is missing build-manifest.json")
    extracted_bundle = extract_dir / "smoke-fast"
    zip_report = work_dir / "report-zip.json"
    launched = _launch_bundle(
        extracted_bundle / "fastbuild-smoke.exe",
        zip_report,
        cwd=work_dir,
        trace_path=work_dir / "launcher-trace-zip.txt",
    )
    if launched.returncode != 0 or not zip_report.is_file():
        raise SystemExit(
            "zip bundle launcher failed with exit code "
            f"{launched.returncode}\n{_display_output(launched)}"
        )
    report = json.loads(zip_report.read_text(encoding="utf-8"))
    report_mismatches = {
        key: {"expected": value, "actual": report.get(key)}
        for key, value in expected.items()
        if report.get(key) != value
    }
    if report_mismatches:
        raise SystemExit(f"zip bundle report mismatch: {report_mismatches}")
    extracted_site = extracted_bundle / "app" / "site-packages"
    try:
        Path(os.path.normcase(str(Path(report["smoke_dep_file"]).resolve()))).relative_to(
            Path(os.path.normcase(str(extracted_site.resolve())))
        )
    except ValueError:
        raise SystemExit("zip bundle imported smoke_dep from outside its bundle") from None

    try:
        from pywing.fastbuild.wininstaller import resolve_iscc

        resolve_iscc()
    except Exception:  # noqa: BLE001 - optional local tool
        print(
            "Inno Setup not available; skipping installer smoke test",
            flush=True,
        )
        return
    installer_cmd = [
        *zip_cmd[:-1],
        "installer",
    ]
    print("building Windows installer:", " ".join(installer_cmd), flush=True)
    installer_build = _run(
        installer_cmd, cwd=REPO_ROOT, env=build_env, timeout=600.0
    )
    if installer_build.stdout:
        print(installer_build.stdout, end="")
    if installer_build.stderr:
        print(installer_build.stderr, end="", file=sys.stderr)
    if installer_build.returncode != 0:
        raise SystemExit(
            f"installer build failed with exit code {installer_build.returncode}\n"
            + _display_output(installer_build)
        )
    installer_path = dist / "smoke-fast.exe"
    if not installer_path.is_file() or installer_path.stat().st_size == 0:
        raise SystemExit(f"installer artifact not found: {installer_path}")
    installer_info = _windows_version_info(installer_path)
    if installer_info.get("ProductName") != "Fastbuild Smoke":
        raise SystemExit(
            f"installer version info mismatch: {installer_info}"
        )
    print("Windows zip and installer packaging verified", flush=True)


def _diagnose_launch_failure(
    bundle: Path,
    report_path: Path,
    launch_env: dict[str, str],
) -> str:
    """Re-run bootstrap directly to surface a Python traceback on failure."""
    if sys.platform == "win32":
        python = bundle / "runtime" / "python.exe"
    else:
        python = bundle / "runtime" / "bin" / "python3"
    if not python.is_file():
        return f"bundled Python not found: {python}"
    try:
        diagnostic = _run(
            [str(python), "-B", "-s", str(bundle / "bootstrap.pyc"), str(report_path)],
            cwd=bundle / "app",
            env=launch_env,
            timeout=120.0,
        )
    except Exception as exc:  # noqa: BLE001 - diagnostic only
        return f"could not run bundled Python: {exc}"
    return (
        f"exit code {diagnostic.returncode}\n"
        + _display_output(diagnostic)
    )


if __name__ == "__main__":
    raise SystemExit(main())
