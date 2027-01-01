from __future__ import annotations

import importlib
import importlib.machinery
import importlib.metadata
import json
import marshal
import os
import plistlib
import shlex
import stat
import subprocess
import sys
import traceback
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner

from pywing import fastbuild
from pywing.cli import main
from pywing.fastbuild import (
    bootstrap,
    builder,
    bytecode,
    deps,
    files,
    hooks,
    launcher,
    macapp,
    notarize,
    packager,
    prune,
    runtime,
    signing,
    stdlib,
    winapp,
    wininstaller,
)
from pywing.project import ExtraResource, load_project, resources_path

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows-only packaging test"
)


def _symlink_or_skip(link: Path, target: str) -> None:
    try:
        link.symlink_to(target)
    except OSError as exc:
        if sys.platform == "win32" and getattr(exc, "winerror", None) == 1314:
            pytest.skip("creating symlinks on Windows requires additional privileges")
        raise


def _demo_project(
    tmp_path: Path,
    *,
    frontend_dist: str = "src",
    build_extra: str = "",
    pyproject: str | None = None,
    source_files: dict[str, str] | None = None,
) -> Path:
    project_dir = tmp_path / "demo"
    (project_dir / "src-pywing").mkdir(parents=True)
    (project_dir / "src").mkdir()
    files = {"src-pywing/main.py": "print('hi')\n"}
    if source_files:
        files.update(source_files)
    for relative, content in files.items():
        path = project_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (project_dir / "src" / "index.html").write_text(
        "<!doctype html>", encoding="utf-8"
    )
    (project_dir / "pywing.toml").write_text(
        '[app]\nname = "demo"\nentry = "src-pywing/main.py"\ntitle = "Demo"\n\n'
        f'[build]\nfrontend_dist = "{frontend_dist}"\n{build_extra}\n',
        encoding="utf-8",
    )
    if pyproject is not None:
        (project_dir / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    return project_dir


def _write_dist(
    site: Path,
    name: str,
    version: str = "1.0",
    *,
    files: dict[str, str | bytes] | None = None,
    requires: list[str] | None = None,
    entry_points: str | None = None,
    top_level: list[str] | None = None,
    editable: bool = False,
    dist_info_files: dict[str, str] | None = None,
    omit_from_record: set[str] | None = None,
    record_extra: list[str] | None = None,
) -> Path:
    site.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for relative, content in (files or {}).items():
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        written.append(Path(relative).as_posix())

    dist_info_name = f"{name.replace('-', '_')}-{version}.dist-info"
    dist_info = site / dist_info_name
    dist_info.mkdir(parents=True, exist_ok=True)
    metadata_lines = [
        "Metadata-Version: 2.1",
        f"Name: {name}",
        f"Version: {version}",
    ]
    for requirement in requires or []:
        metadata_lines.append(f"Requires-Dist: {requirement}")
    metadata = "\n".join(metadata_lines) + "\n"
    (dist_info / "METADATA").write_text(metadata, encoding="utf-8")
    written.append(f"{dist_info_name}/METADATA")
    if top_level:
        (dist_info / "top_level.txt").write_text(
            "\n".join(top_level) + "\n", encoding="utf-8"
        )
        written.append(f"{dist_info_name}/top_level.txt")
    if entry_points is not None:
        (dist_info / "entry_points.txt").write_text(entry_points, encoding="utf-8")
        written.append(f"{dist_info_name}/entry_points.txt")
    if editable:
        (dist_info / "direct_url.json").write_text(
            json.dumps({"dir_info": {"editable": True}, "url": "file:///tmp/x"}),
            encoding="utf-8",
        )
        written.append(f"{dist_info_name}/direct_url.json")
    for filename, content in (dist_info_files or {}).items():
        (dist_info / filename).write_text(content, encoding="utf-8")
        represented = f"{dist_info_name}/{filename}"
        if filename not in (omit_from_record or set()):
            written.append(represented)

    omitted = omit_from_record or set()
    record_lines = [f"{path},," for path in written if path not in omitted]
    record_lines.extend(f"{line},," for line in (record_extra or []))
    record_lines.append(f"{dist_info_name}/RECORD,,")
    (dist_info / "RECORD").write_text(
        "\n".join(record_lines) + "\n", encoding="utf-8"
    )
    return dist_info


def _site_distributions(site: Path):
    return list(importlib.metadata.distributions(path=[str(site)]))


def _fake_runtime(tmp_path: Path, *, python_series: str | None = None) -> Path:
    runtime_dir = tmp_path / "runtime"
    (runtime_dir / "bin").mkdir(parents=True)
    python = runtime_dir / "bin" / "python3"
    python.write_text("#!/bin/sh\n", encoding="utf-8")
    python.chmod(0o755)
    if python_series is None:
        python_series = f"{sys.version_info.major}.{sys.version_info.minor}"
    if python_series:
        (runtime_dir / "lib" / f"python{python_series}").mkdir(parents=True)
    (runtime_dir / "marker.txt").write_text("runtime", encoding="utf-8")
    return runtime_dir


def _fake_launcher(tmp_path: Path) -> Path:
    launcher = tmp_path / "launcher"
    launcher.write_bytes(b"launcher")
    launcher.chmod(0o755)
    return launcher


@pytest.fixture(autouse=True)
def _default_fake_host_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    host = tmp_path / "pywing_host_fake"
    host.write_bytes(b"pywing-host")
    host.chmod(0o755)
    monkeypatch.setattr(builder, "ensure_host_exe", lambda *a, **kw: host)
    return host


def _fake_windows_launcher(target, project, options, *, log=None) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"launcher")
    return target


def _pyc_strings(path: Path) -> set[str]:
    code = marshal.loads(path.read_bytes()[16:])
    seen: set[str] = set()
    stack = [code]
    while stack:
        current = stack.pop()
        for item in current.co_consts:
            if isinstance(item, str):
                seen.add(item)
            elif hasattr(item, "co_consts"):
                stack.append(item)
    return seen


def test_project_parses_fast_build_options(tmp_path: Path) -> None:
    project_dir = _demo_project(
        tmp_path,
        build_extra=(
            'include_packages = ["extra-pkg"]\n'
            'exclude_packages = ["skip-pkg"]\n'
            'extras = ["speed"]\n'
            'hookspath = ["hooks"]\n'
            'runtime_hooks = ["hooks/rth.py"]\n'
            'icon = "assets/AppIcon.icns"\n'
            "precompile = false\n"
            "prune_stdlib = false\n"
            'include_stdlib = ["sqlite3", "email.parser"]\n'
            'exclude_stdlib = ["unittest"]\n'
        ),
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            'title = "Demo"',
            'title = "Demo"\nbundle_id = "com.example.demo"',
        ),
        encoding="utf-8",
    )
    project = load_project(project_dir)
    options = project.fast_options
    assert options.include_packages == ("extra-pkg",)
    assert options.exclude_packages == ("skip-pkg",)
    assert options.extras == ("speed",)
    assert options.hookspath == ((project_dir / "hooks").resolve(),)
    assert options.runtime_hooks == ((project_dir / "hooks" / "rth.py").resolve(),)
    assert options.icon == (project_dir / "assets" / "AppIcon.icns").resolve()
    assert options.precompile is False
    assert options.prune_stdlib is False
    assert options.include_stdlib == ("sqlite3", "email.parser")
    assert options.exclude_stdlib == ("unittest",)
    assert project.bundle_id == "com.example.demo"

    bad_dir = _demo_project(tmp_path / "bad", build_extra='include_packages = "x"\n')
    with pytest.raises(ValueError, match=r"\[build\].include_packages"):
        load_project(bad_dir)
    bad_prune = _demo_project(
        tmp_path / "bad-prune", build_extra='prune_stdlib = "yes"\n'
    )
    with pytest.raises(ValueError, match=r"\[build\].prune_stdlib"):
        load_project(bad_prune)
    bad_modules = _demo_project(
        tmp_path / "bad-modules", build_extra='include_stdlib = ["bad-name"]\n'
    )
    with pytest.raises(ValueError, match=r"\[build\].include_stdlib"):
        load_project(bad_modules)
    bad_exclude = _demo_project(
        tmp_path / "bad-exclude", build_extra='exclude_stdlib = [1]\n'
    )
    with pytest.raises(ValueError, match=r"\[build\].exclude_stdlib"):
        load_project(bad_exclude)


def test_hook_helpers_and_entry_point_provider(tmp_path: Path, monkeypatch) -> None:
    site = tmp_path / "site"
    _write_dist(
        site,
        "helperpkg",
        files={
            "helperpkg/__init__.py": "",
            "helperpkg/sub/__init__.py": "",
            "helperpkg/sub/mod.py": "",
        },
        top_level=["helperpkg"],
    )
    dist = next(
        item
        for item in _site_distributions(site)
        if deps.distribution_name(item) == "helperpkg"
    )

    def fake_distribution(name: str):
        if deps.canonicalize_name(name) == "helperpkg":
            return dist
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(hooks.importlib.metadata, "distribution", fake_distribution)
    assert hooks.collect_submodules("helperpkg") == [
        "helperpkg",
        "helperpkg.sub",
        "helperpkg.sub.mod",
    ]
    assert hooks.collect_data_files("helperpkg") == ["helperpkg"]
    assert hooks.collect_dynamic_libs("helperpkg") == ["helperpkg"]
    assert hooks.copy_metadata("helperpkg") == ["helperpkg"]

    provider_dir = tmp_path / "provider-hooks"
    provider_dir.mkdir()
    hook_file = provider_dir / "hook-helperpkg.py"
    hook_file.write_text("hidden_imports = []\n", encoding="utf-8")

    class FakeEntryPoint:
        name = "provider"

        def load(self):
            return lambda: [str(provider_dir)]

    monkeypatch.setattr(
        hooks.importlib.metadata,
        "entry_points",
        lambda group=None: [FakeEntryPoint()],
    )
    registry = hooks.HookRegistry([], project_root=tmp_path, warnings=[])
    spec = registry.find("helperpkg")
    assert spec is not None
    assert spec.source == hook_file.resolve()


def test_runtime_triple_maps_platforms(monkeypatch) -> None:
    monkeypatch.setattr(runtime.sys, "platform", "darwin")
    monkeypatch.setattr(runtime.platform, "machine", lambda: "arm64")
    assert runtime.runtime_triple() == "aarch64-apple-darwin"

    monkeypatch.setattr(runtime.sys, "platform", "win32")
    monkeypatch.setattr(runtime.platform, "machine", lambda: "AMD64")
    assert runtime.runtime_triple() == "x86_64-pc-windows-msvc"

    monkeypatch.setattr(runtime.sys, "platform", "linux")
    monkeypatch.setattr(runtime.platform, "machine", lambda: "x86_64")
    assert runtime.runtime_triple() == "x86_64-unknown-linux-gnu"


def test_replace_path_retries_transient_windows_permission_error(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "marker.txt").write_text("ok", encoding="utf-8")
    target = tmp_path / "target"

    real_replace = os.replace
    calls: list[tuple[Path, Path]] = []

    def flaky_replace(src, dst):
        calls.append((Path(src), Path(dst)))
        if len(calls) < 3:
            raise PermissionError(5, "access denied")
        real_replace(src, dst)

    sleeps: list[float] = []
    monkeypatch.setattr(files.sys, "platform", "win32")
    monkeypatch.setattr(files.os, "replace", flaky_replace)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: sleeps.append(seconds))

    files.replace_path(source, target)

    assert len(calls) == 3
    assert sleeps == [0.1, 0.1]
    assert (target / "marker.txt").read_text(encoding="utf-8") == "ok"
    assert not source.exists()


def test_replace_path_does_not_retry_outside_windows(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    target = tmp_path / "target"

    calls: list[tuple[Path, Path]] = []
    sleeps: list[float] = []

    def failing_replace(src, dst):
        calls.append((Path(src), Path(dst)))
        raise PermissionError(5, "access denied")

    monkeypatch.setattr(files.sys, "platform", "linux")
    monkeypatch.setattr(files.os, "replace", failing_replace)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: sleeps.append(seconds))

    with pytest.raises(PermissionError):
        files.replace_path(source, target)

    assert len(calls) == 1
    assert sleeps == []


def _fake_http_response(chunks: list[bytes], content_length: int):
    class Response:
        headers = {"Content-Length": str(content_length)}

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

        def read(self, size: int = -1) -> bytes:
            return chunks.pop(0) if chunks else b""

    return Response()


def test_download_file_retries_incomplete_response(
    tmp_path: Path, monkeypatch
) -> None:
    dest = tmp_path / "runtime.tar.gz.part"
    responses = [
        _fake_http_response([b"short"], content_length=10),
        _fake_http_response([b"hello", b"world"], content_length=10),
    ]
    requests: list[str] = []
    sleeps: list[float] = []

    def fake_http_request(url: str, **kwargs):
        requests.append(url)
        return responses.pop(0)

    messages: list[str] = []
    monkeypatch.setattr(runtime, "_http_request", fake_http_request)
    monkeypatch.setattr(runtime.time, "sleep", lambda seconds: sleeps.append(seconds))

    runtime._download_file(
        "https://example.invalid/python.tar.gz",
        dest,
        log=messages.append,
    )

    assert len(requests) == 2
    assert sleeps == [2.0]
    assert dest.read_bytes() == b"helloworld"
    assert any("incomplete download" in message for message in messages)


def test_download_file_raises_after_retries_exhausted(
    tmp_path: Path, monkeypatch
) -> None:
    dest = tmp_path / "runtime.tar.gz.part"
    responses = [
        _fake_http_response([b"short"], content_length=10) for _ in range(3)
    ]
    sleeps: list[float] = []

    monkeypatch.setattr(
        runtime, "_http_request", lambda url, **kwargs: responses.pop(0)
    )
    monkeypatch.setattr(runtime.time, "sleep", lambda seconds: sleeps.append(seconds))

    with pytest.raises(RuntimeError, match="failed to download runtime"):
        runtime._download_file("https://example.invalid/python.tar.gz", dest)

    assert sleeps == [2.0, 4.0]
    assert not dest.exists()


def test_prune_runtime_drops_unused_parts(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    py_dir = runtime_dir / "lib" / "python3.12"
    (py_dir / "site-packages").mkdir(parents=True)
    (py_dir / "os.py").write_text("", encoding="utf-8")
    for name in ("ensurepip", "idlelib", "tkinter", "turtledemo", "lib2to3", "pydoc_data"):
        (py_dir / name).mkdir()
        (py_dir / name / "junk.py").write_text("x", encoding="utf-8")
    (py_dir / "config-3.12-darwin").mkdir()
    (runtime_dir / "lib" / "tklib").mkdir()
    (runtime_dir / "lib" / "libpython3.12.dylib").write_bytes(b"x")
    (runtime_dir / "include").mkdir()
    (runtime_dir / "bin").mkdir()
    (runtime_dir / "bin" / "python3").write_text("", encoding="utf-8")
    (runtime_dir / "bin" / "pip3").write_text("", encoding="utf-8")

    runtime._prune_runtime(runtime_dir)

    assert (py_dir / "os.py").is_file()
    assert (runtime_dir / "bin" / "python3").is_file()
    assert not (py_dir / "site-packages").exists()
    assert not (py_dir / "tkinter").exists()
    assert (runtime_dir / "lib" / "libpython3.12.dylib").is_file()
    assert not (runtime_dir / "bin" / "pip3").exists()
    assert not (runtime_dir / "include").exists()


def test_ensure_runtime_redownloads_cache_without_libpython(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime.sys, "platform", "darwin")
    monkeypatch.setattr(runtime, "cache_root", lambda: tmp_path)
    monkeypatch.setattr(
        runtime.platform, "machine", lambda: "arm64"
    )
    monkeypatch.setattr(
        runtime, "resolve_runtime_asset", lambda minor, triple, **kw: "https://example.invalid/python.tar.gz"
    )
    runtime_dir = tmp_path / "runtimes" / f"cpython-3.12-{runtime.runtime_triple()}"
    (runtime_dir / "bin").mkdir(parents=True)
    (runtime_dir / "bin" / "python3").write_bytes(b"python")
    (runtime_dir / "lib" / "python3.12").mkdir(parents=True)
    (runtime_dir / ".pywing-runtime").write_text(
        "old\npruned=2\n", encoding="utf-8"
    )
    downloads: list[str] = []

    def fake_download(url: str, dest: Path, **kwargs) -> None:
        downloads.append(url)
        dest.write_bytes(b"archive")

    def fake_extract(archive: Path, dest: Path) -> None:
        payload = dest / "python"
        (payload / "bin").mkdir(parents=True)
        (payload / "bin" / "python3").write_bytes(b"python")
        (payload / "lib" / "python3.12").mkdir(parents=True)
        (payload / "lib" / "libpython3.12.dylib").write_bytes(b"libpython")

    monkeypatch.setattr(runtime, "_download_file", fake_download)
    monkeypatch.setattr(runtime, "_safe_extract_tar", fake_extract)

    result = runtime.ensure_runtime()

    assert downloads
    assert result == runtime_dir
    assert (result / "lib" / "libpython3.12.dylib").is_file()


def test_prune_runtime_windows_layout_keeps_stdlib(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    lib = runtime_dir / "Lib"
    dlls = runtime_dir / "DLLs"
    (lib / "logging").mkdir(parents=True)
    (lib / "logging" / "__init__.py").write_text("import threading\n", encoding="utf-8")
    (lib / "threading.py").write_text("", encoding="utf-8")
    for name in ("ensurepip", "idlelib", "tkinter", "turtledemo", "lib2to3", "pydoc_data", "site-packages", "test"):
        (lib / name).mkdir(parents=True)
        (lib / name / "junk.py").write_text("x", encoding="utf-8")
    (runtime_dir / "tcl" / "tcl8.6").mkdir(parents=True)
    dlls.mkdir(parents=True)
    (dlls / "tcl86t.dll").write_bytes(b"x")
    (dlls / "_tkinter.pyd").write_bytes(b"x")
    (dlls / "_sqlite3.pyd").write_bytes(b"x")
    (runtime_dir / "python.exe").write_bytes(b"x")
    (runtime_dir / "include").mkdir()

    runtime._prune_runtime(runtime_dir)

    assert (lib / "threading.py").is_file()
    assert (lib / "logging" / "__init__.py").is_file()
    assert (dlls / "_sqlite3.pyd").is_file()
    assert (runtime_dir / "python.exe").is_file()
    for name in ("ensurepip", "idlelib", "tkinter", "turtledemo", "lib2to3", "pydoc_data", "site-packages", "test"):
        assert not (lib / name).exists()
    assert not (runtime_dir / "tcl").exists()
    assert not (dlls / "tcl86t.dll").exists()
    assert not (dlls / "_tkinter.pyd").exists()
    assert not (runtime_dir / "include").exists()


def test_pywing_runtime_dependencies_include_plugin_resolver_packaging(tmp_path: Path) -> None:
    site = tmp_path / "site"
    _write_dist(
        site,
        "pywing",
        files={"pywing/__init__.py": ""},
        requires=[
            "click>=8.1",
            "packaging>=24",
            "watchdog>=4.0",
            "pyobjc-framework-Cocoa>=10.0; sys_platform == 'darwin'",
            "pyobjc-framework-WebKit>=10.0; sys_platform == 'darwin'",
        ],
        top_level=["pywing"],
    )
    for name in (
        "click",
        "packaging",
        "watchdog",
        "pyobjc-framework-Cocoa",
        "pyobjc-framework-WebKit",
    ):
        module = name.replace("-", "_").replace(".", "_")
        _write_dist(site, name, files={f"{module}.py": ""}, top_level=[module])

    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    expected = {
        "darwin": {"packaging"},
        "win32": {"packaging"},
    }.get(sys.platform, {"packaging"})
    assert names == expected
    assert not ({"click", "watchdog"} & names)


def test_app_declared_build_package_is_still_bundled(tmp_path: Path) -> None:
    site = tmp_path / "site"
    _write_dist(
        site,
        "pywing",
        files={"pywing/__init__.py": ""},
        requires=["click>=8.1"],
        top_level=["pywing"],
    )
    _write_dist(site, "click", files={"click/__init__.py": ""}, top_level=["click"])

    project_dir = _demo_project(
        tmp_path,
        pyproject=(
            '[project]\nname = "demo"\nversion = "1.0.0"\n'
            'dependencies = ["click"]\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    assert "click" in {package.name for package in plan.packages}


def test_copy_pywing_runtime_prunes_build_and_other_platforms(
    tmp_path: Path,
) -> None:
    source = tmp_path / "pywing"
    source_files = [
        "__init__.py",
        "app.py",
        "cli.py",
        "devserver.py",
        "fastbuild/__init__.py",
        "fastbuild/deps.py",
        "templates/app/index.html",
        "plugins/__init__.py",
        "plugins/config.py",
        "plugins/package_template.py",
        "platforms/__init__.py",
        "platforms/base.py",
        "platforms/mac/host.py",
        "platforms/win/host.py",
        "platforms/linux/host.py",
        "assets/bridge.js",
    ]
    for relative in source_files:
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("content", encoding="utf-8")
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "app.cpython-312.pyc").write_bytes(b"bytecode")
    (source / "stale.pyc").write_bytes(b"bytecode")

    for platform_name, expected_platform in (
        ("darwin", "mac"),
        ("win32", "win"),
        ("linux", "linux"),
    ):
        destination = tmp_path / f"out-{platform_name}" / "pywing"
        files.copy_pywing_runtime(
            source, destination, platform_name=platform_name
        )
        assert (destination / "__init__.py").is_file()
        assert (destination / "app.py").is_file()
        assert (destination / "plugins" / "config.py").is_file()
        assert (destination / "assets" / "bridge.js").is_file()
        assert not (destination / "cli.py").exists()
        assert not (destination / "devserver.py").exists()
        assert not (destination / "fastbuild").exists()
        assert not (destination / "templates").exists()
        assert not (destination / "plugins" / "package_template.py").exists()
        assert not list(destination.rglob("*.pyc"))
        assert not list(destination.rglob("__pycache__"))
        for platform_dir in ("mac", "win", "linux"):
            assert (destination / "platforms" / platform_dir).is_dir() == (
                platform_dir == expected_platform
            )
        assert (
            destination / "platforms" / expected_platform / "host.py"
        ).is_file()


def test_resolves_transitive_deps_extras_markers_and_copies_metadata(tmp_path: Path) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""}, top_level=["pywing"])
    _write_dist(
        site,
        "rootpkg",
        requires=[
            "deepdep>=1; python_version >= '3.0'",
            "optionaldep; extra == 'speed'",
            "skipme; extra == 'test'",
            "winonly; sys_platform == 'win32'",
        ],
        files={"rootpkg/__init__.py": "", "rootpkg/data.txt": "data"},
        top_level=["rootpkg"],
    )
    _write_dist(
        site,
        "deepdep",
        requires=["transdep"],
        files={
            "deepdep/__init__.py": "",
            "deepdep/sub.py": "",
            "deepdep/data.json": "{}",
        },
        top_level=["deepdep"],
        dist_info_files={"NOTICE.txt": "extra metadata"},
        omit_from_record={"NOTICE.txt"},
    )
    _write_dist(site, "transdep", files={"transdep.py": ""}, top_level=["transdep"])
    _write_dist(site, "optionaldep", files={"optionaldep.py": ""})
    _write_dist(site, "extraopt", files={"extraopt.py": ""})
    _write_dist(site, "skipme", files={"skipme.py": ""})
    _write_dist(site, "winonly", files={"winonly.py": ""})
    _write_dist(site, "myapp", files={"myapp/__init__.py": ""})

    project_dir = _demo_project(
        tmp_path,
        build_extra='extras = ["speed"]\n',
        pyproject=(
            '[project]\nname = "myapp"\nversion = "0.5.0"\n'
            'dependencies = ["rootpkg[speed]>=1"]\n'
            '[project.optional-dependencies]\n'
            'speed = ["extraopt"]\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    expected = {"rootpkg", "deepdep", "transdep", "optionaldep", "extraopt"}
    if sys.platform == "win32":
        expected.add("winonly")
    assert names == expected
    assert "skipme" not in names
    reasons = {package.name: package.reasons for package in plan.packages}
    assert any("pyproject.toml" in reason for reason in reasons["rootpkg"])
    assert any("optional-dependencies" in reason for reason in reasons["extraopt"])
    assert "required by deepdep" in reasons["transdep"]

    target = tmp_path / "out-site"
    deps.copy_dependencies(plan, target)
    assert (target / "rootpkg" / "__init__.py").is_file()
    assert (target / "rootpkg" / "data.txt").read_text() == "data"
    assert (target / "deepdep" / "sub.py").is_file()
    assert (target / "deepdep" / "data.json").is_file()
    assert (target / "transdep.py").is_file()
    assert (target / "rootpkg-1.0.dist-info" / "METADATA").is_file()
    assert (target / "rootpkg-1.0.dist-info" / "top_level.txt").is_file()
    # dist-info files missing from RECORD are still copied.
    assert (target / "deepdep-1.0.dist-info" / "NOTICE.txt").is_file()
    if sys.platform == "win32":
        assert (target / "winonly.py").is_file()
    else:
        assert not (target / "winonly.py").exists()
    assert not (target / "skipme.py").exists()
    assert not (target / "myapp").exists()


def test_ast_scan_plugins_local_modules_and_editable_skip(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(site, "importedpkg", files={"importedpkg/__init__.py": ""})
    _write_dist(site, "dynpkg", files={"dynpkg/__init__.py": ""})
    _write_dist(
        site,
        "acme-plugin",
        files={
            "acme_plugin/__init__.py": "",
            "acme_plugin/extra.py": "",
        },
        requires=["plugindep"],
        top_level=["acme_plugin"],
        entry_points="[pywing.plugins]\nacme = acme_plugin:create\n",
    )
    _write_dist(site, "plugindep", files={"plugindep.py": ""})
    _write_dist(
        site,
        "editablepkg",
        files={"editablepkg/__init__.py": "", "__editable__.pth": ""},
        editable=True,
    )

    project_dir = _demo_project(
        tmp_path,
        build_extra="",
        source_files={
            "src-pywing/main.py": (
                "import importlib\n"
                "import importedpkg\n"
                "import mylocal\n"
                "from localpkg import thing\n"
                "importlib.import_module('dynpkg')\n"
                "try:\n"
                "    import missingpkg\n"
                "except ImportError:\n"
                "    pass\n"
                "import editablepkg\n"
            ),
            "src-pywing/mylocal.py": "thing = 1\n",
            "src-pywing/localpkg/__init__.py": "thing = 1\n",
        },
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + "\n[plugins.acme]\ntoken = \"x\"\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        deps, "plugin_import_targets", lambda config: ["acme_plugin"]
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    assert {"importedpkg", "dynpkg", "acme-plugin", "plugindep"} <= names
    assert "editablepkg" not in names
    assert "mylocal" not in names and "localpkg" not in names
    reasons = {package.name: package.reasons for package in plan.packages}
    assert any("imported by src-pywing/main.py" in reason for reason in reasons["importedpkg"])
    assert any("imported by src-pywing/main.py" in reason for reason in reasons["dynpkg"])
    assert any("plugin module 'acme_plugin'" in reason for reason in reasons["acme-plugin"])
    assert "required by acme-plugin" in reasons["plugindep"]
    assert any("missingpkg" in warning for warning in plan.warnings)
    assert any("editable distribution 'editablepkg'" in warning for warning in plan.warnings)

    target = tmp_path / "out-site"
    deps.copy_dependencies(plan, target)
    assert "acme = acme_plugin:create" in (
        target / "acme_plugin-1.0.dist-info" / "entry_points.txt"
    ).read_text(encoding="utf-8")


def _import_scan_project(
    tmp_path: Path, build_extra: str = ""
) -> tuple[Path, Path]:
    site = tmp_path / "site"
    for dist_name, top_level in (
        ("pywing", "pywing"),
        ("pytest", "pytest"),
        ("backdep", "backdep"),
        ("scriptdep", "scriptdep"),
        ("frontenddep", "frontenddep"),
        ("secretdep", "secretdep"),
    ):
        _write_dist(site, dist_name, files={f"{top_level}.py": ""})
    project_dir = _demo_project(
        tmp_path,
        build_extra=build_extra,
        source_files={
            "src-pywing/main.py": "import backdep\n",
            "src-pywing/secret.py": "import secretdep\n",
            "tests/test_app.py": "import pytest\n",
            "src-pywing/tests/test_inner.py": "import pytest\n",
            "scripts/release.py": "import scriptdep\n",
            "src/tool.py": "import frontenddep\n",
        },
    )
    return site, project_dir


def test_import_scan_skips_tests_and_frontend_dir_by_default(
    tmp_path: Path,
) -> None:
    site, project_dir = _import_scan_project(tmp_path)
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    assert "backdep" in names
    assert "scriptdep" in names
    assert not {"pytest", "frontenddep"} & names


def test_import_scan_honors_build_files_whitelist_and_exclusions(
    tmp_path: Path,
) -> None:
    site, project_dir = _import_scan_project(
        tmp_path,
        build_extra=(
            'files = ["pywing.toml", "src-pywing/**", "dist-frontend/**", '
            '"!src-pywing/secret.py", "!src-pywing/tests/**"]\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    assert "backdep" in names
    assert not {"pytest", "scriptdep", "frontenddep", "secretdep"} & names


def test_explicit_exclude_path_traversal_and_hooks(tmp_path: Path) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(
        site,
        "hookedpkg",
        requires=["excluded-dep"],
        files={
            "hookedpkg/__init__.py": "",
            "hookedpkg/tests/test_x.py": "",
        },
    )
    _write_dist(site, "hookdep", files={"hookdep.py": ""})
    _write_dist(site, "hook-dep", files={"hook_dep.py": ""})
    _write_dist(site, "excluded-dep", files={"excluded_dep.py": ""})
    _write_dist(
        site,
        "traversalpkg",
        files={"traversalpkg.py": ""},
        record_extra=["../evil.py", "/abs.py"],
    )

    project_dir = _demo_project(
        tmp_path,
        build_extra='hookspath = ["hooks"]\ninclude_packages = ["traversalpkg"]\n',
        pyproject=(
            '[project]\nname = "myapp"\nversion = "0.1.0"\n'
            'dependencies = ["hookedpkg"]\n'
        ),
    )
    hooks_dir = project_dir / "hooks"
    hooks_dir.mkdir()
    (hooks_dir / "hook-hookedpkg.py").write_text(
        "hidden_imports = ['hookdep']\n"
        "include_distributions = ['hook-dep']\n"
        "runtime_hooks = ['rth_hook.py']\n"
        "excludes = ['hookedpkg.tests', 'excluded-dep']\n",
        encoding="utf-8",
    )
    (hooks_dir / "rth_hook.py").write_text(
        "print('runtime hook')\n", encoding="utf-8"
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    names = {package.name for package in plan.packages}
    assert names == {"hookedpkg", "hookdep", "hook-dep", "traversalpkg"}
    assert "excluded-dep" not in names
    assert plan.hooks_applied[0]["hook"] == "hook-hookedpkg.py"
    assert plan.runtime_hooks == [(hooks_dir / "rth_hook.py").resolve()]

    target = tmp_path / "out-site"
    deps.copy_dependencies(plan, target)
    assert (target / "hookedpkg" / "__init__.py").is_file()
    assert not (target / "hookedpkg" / "tests").exists()
    assert (target / "hookdep.py").is_file()
    assert (target / "hook_dep.py").is_file()
    assert (target / "traversalpkg.py").is_file()
    assert not (target / "evil.py").exists()


def test_bootstrap_processes_pth_hooks_argv_and_exit_code(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    site = bundle / "app" / "site-packages"
    (site / "extra").mkdir(parents=True)
    (site / "extra" / "pthmod.py").write_text("VALUE = 42\n", encoding="utf-8")
    (site / "example.pth").write_text("extra\n", encoding="utf-8")
    hook = site / "_pywing" / "runtime_hooks" / "000_hook.py"
    hook.parent.mkdir(parents=True)
    hook.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "Path(os.environ['HOOK_MARKER']).write_text(json.dumps({"
        "'frozen': getattr(sys, 'pywing_frozen', False), "
        "'argv': sys.argv, "
        "'resources': os.environ.get('PYWING_RESOURCES_DIR')}))\n",
        encoding="utf-8",
    )
    entry = bundle / "app" / "src-pywing" / "main.py"
    entry.parent.mkdir(parents=True)
    entry.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "import pthmod\n"
        "Path(os.environ['ENTRY_MARKER']).write_text(json.dumps({"
        "'name': __name__, 'file': __file__, 'argv': sys.argv, "
        "'path0': sys.path[0], 'pthmod': pthmod.VALUE, "
        "'frozen': getattr(sys, 'pywing_frozen', False)}))\n"
        "raise SystemExit(int(os.environ.get('EXIT_CODE', '0')))\n",
        encoding="utf-8",
    )
    (bundle / "bootstrap.py").write_text(
        bootstrap.render_bootstrap(
            "src-pywing/main.py", ["_pywing/runtime_hooks/000_hook.py"]
        ),
        encoding="utf-8",
    )
    hook_marker = tmp_path / "hook.json"
    entry_marker = tmp_path / "entry.json"
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"}
    }
    env.update(
        {
            "HOOK_MARKER": str(hook_marker),
            "ENTRY_MARKER": str(entry_marker),
            "EXIT_CODE": "0",
        }
    )
    result = subprocess.run(
        [sys.executable, "-B", "-s", str(bundle / "bootstrap.py"), "alpha", "--beta"],
        cwd=str(bundle),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    hook_data = json.loads(hook_marker.read_text())
    assert hook_data["frozen"] is True
    assert hook_data["argv"] == [str(entry.resolve()), "alpha", "--beta"]
    assert (
        Path(hook_data["resources"]).resolve()
        == (bundle / "resources").resolve()
    )
    data = json.loads(entry_marker.read_text())
    assert data["name"] == "__main__"
    assert Path(data["file"]).resolve() == entry.resolve()
    assert data["argv"] == [str(entry.resolve()), "alpha", "--beta"]
    assert Path(data["path0"]).resolve() == entry.parent.resolve()
    assert data["pthmod"] == 42
    assert data["frozen"] is True

    env["EXIT_CODE"] = "7"
    result = subprocess.run(
        [sys.executable, "-B", "-s", str(bundle / "bootstrap.py")],
        cwd=str(bundle),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 7



def _write_test_file(path: Path, content: str | bytes = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def _stdlib_runtime_tree(tmp_path: Path) -> tuple[Path, Path]:
    runtime_dir = tmp_path / "runtime"
    root = runtime_dir / "lib" / "python3.12"
    dyn = root / "lib-dynload"
    dyn.mkdir(parents=True)
    modules = {
        "sys_dummy.py": "",
        "site.py": "import _sitebuiltins\n",
        "_sitebuiltins.py": "import sys\n",
        "os.py": "import sys\n",
        "codecs.py": "import sys\n",
        "encodings/__init__.py": "import codecs\n",
        "encodings/utf_8.py": "import codecs\n",
        "encodings/cp932.py": "import _codecs_jp\n",
        "encodings/idna.py": "import stringprep\nimport unicodedata\n",
        "stringprep.py": "import unicodedata\n",
        "json/__init__.py": "from .decoder import loads\n",
        "json/decoder.py": "import re\nimport _json\n",
        "json/tool.py": "import argparse\n",
        "json/__main__.py": "import json.tool\n",
        "re.py": "import enum\n",
        "enum.py": "import sys\n",
        "email/__init__.py": "",
        "email/parser.py": "import re\n",
        "email/unused.py": "import sqlite3\n",
        "sqlite3/__init__.py": "from . import dbapi2\n",
        "sqlite3/dbapi2.py": "import _sqlite3\n",
        "sqlite3/unused.py": "import json\n",
        "argparse.py": "import sys\n",
        "unused_module.py": "import tarfile\n",
        "tarfile.py": "import sys\n",
        "zlib.py": "import sys\n",
        "unittest/__init__.py": "import unittest.case\n",
        "unittest/case.py": "import sys\n",
        "pickle.py": "import _pickle\n\ndef test():\n    import doctest\n",
        "doctest.py": "import unittest\n",
        "multiprocessing/__init__.py": "import multiprocessing.connection\n",
        "multiprocessing/connection.py": (
            "def _xml():\n    import xmlrpc.client\n"
        ),
        "xmlrpc/__init__.py": "",
        "xmlrpc/client.py": "import http.client\n",
        "http/__init__.py": "",
        "http/client.py": "import sys\n",
        "ast.py": "def main():\n    import argparse\n",
        "_strptime.py": "import re\n",
        "importlib/__init__.py": "import sys\n",
        "runpy.py": "import importlib\n",
        "pathlib.py": "import ntpath\n",
        "typing.py": "import sys\n",
        "collections/__init__.py": "import sys\n",
        "weakref.py": "import sys\n",
        "abc.py": "import sys\n",
        "functools.py": "import sys\n",
        "warnings.py": "import sys\n",
        "linecache.py": "import sys\n",
        "traceback.py": "import sys\n",
        "types.py": "import sys\n",
        "io.py": "import sys\n",
        "stat.py": "import sys\n",
        "locale.py": "import sys\n",
        "keyword.py": "pass\n",
        "copyreg.py": "pass\n",
        "operator.py": "pass\n",
        "heapq.py": "pass\n",
        "reprlib.py": "pass\n",
        "genericpath.py": "pass\n",
        "posixpath.py": "pass\n",
        "ntpath.py": "pass\n",
        "_collections_abc.py": "pass\n",
        "_weakrefset.py": "pass\n",
    }
    for relative, content in modules.items():
        _write_test_file(root / relative, content)
    extensions = {
        "unicodedata.cpython-312-darwin.so": b"u" * 400,
        "_codecs_jp.cpython-312-darwin.so": b"j" * 300,
        "_json.cpython-312-darwin.so": b"json",
        "_sqlite3.cpython-312-darwin.so": b"sqlite",
        "zlib.cpython-312-darwin.so": b"zlib",
        "unused_ext.cpython-312-darwin.so": b"unused",
    }
    for filename, content in extensions.items():
        _write_test_file(dyn / filename, content)
    return runtime_dir, root


def _stdlib_app(tmp_path: Path, main_source: str = "import json\n") -> Path:
    app_dir = tmp_path / "app"
    _write_test_file(app_dir / "src-pywing" / "main.py", main_source)
    return app_dir


def test_stdlib_pruning_keeps_import_closure_and_encodings_fallback(
    tmp_path: Path,
) -> None:
    runtime_dir, root = _stdlib_runtime_tree(tmp_path)
    app_dir = _stdlib_app(tmp_path, "import json\nimport time\nimport mypkg\n")
    site = app_dir / "site-packages"
    _write_test_file(
        site / "mypkg" / "__init__.py", "from . import localmod, worker\n"
    )
    _write_test_file(site / "mypkg" / "localmod.py", "import email.parser\n")
    _write_test_file(site / "mypkg" / "worker.py", "import zlib\n")

    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=app_dir / "src-pywing" / "main.py",
        include=(),
        exclude=(),
    )

    assert result.pruned is True
    assert result.removed_files > 0
    assert (root / "json" / "__init__.py").is_file()
    assert (root / "json" / "decoder.py").is_file()
    assert (root / "lib-dynload" / "_json.cpython-312-darwin.so").is_file()
    assert (root / "email" / "parser.py").is_file()
    assert (root / "zlib.py").is_file()
    assert (root / "_strptime.py").is_file()
    # encodings is a dynamic-import fallback: all codecs are kept.
    assert (root / "encodings" / "cp932.py").is_file()
    assert (root / "lib-dynload" / "_codecs_jp.cpython-312-darwin.so").is_file()
    assert (root / "encodings" / "idna.py").is_file()
    assert (root / "stringprep.py").is_file()
    assert (root / "lib-dynload" / "unicodedata.cpython-312-darwin.so").is_file()
    # Unused modules, packages, and extensions are removed.
    assert not (root / "json" / "tool.py").exists()
    assert not (root / "json" / "__main__.py").exists()
    assert not (root / "unused_module.py").exists()
    assert not (root / "tarfile.py").exists()
    assert not (root / "sqlite3").exists()
    assert not (root / "unittest").exists()
    assert not (root / "lib-dynload" / "_sqlite3.cpython-312-darwin.so").exists()
    assert not (root / "lib-dynload" / "unused_ext.cpython-312-darwin.so").exists()


def test_stdlib_pruning_main_and_type_checking_guards_and_project_scripts(
    tmp_path: Path,
) -> None:
    runtime_dir, root = _stdlib_runtime_tree(tmp_path)
    app_dir = _stdlib_app(tmp_path, "import mypkg\n")
    site = app_dir / "site-packages"
    _write_test_file(
        site / "mypkg" / "__init__.py",
        "from typing import TYPE_CHECKING\n"
        "from . import localmod\n"
        "if __name__ == '__main__':\n"
        "    import argparse\n"
        "if TYPE_CHECKING:\n"
        "    import tarfile\n",
    )
    _write_test_file(site / "mypkg" / "localmod.py", "import sys\n")
    _write_test_file(
        app_dir / "src-pywing" / "helper_script.py",
        "import email.parser\n"
        "if __name__ == '__main__':\n"
        "    import sqlite3.dbapi2\n",
    )

    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=app_dir / "src-pywing" / "main.py",
    )

    assert result.pruned is True
    assert not (root / "argparse.py").exists()
    assert not (root / "tarfile.py").exists()
    # Project scripts not imported by the entry point are still scanned,
    # including their __main__ blocks (they may be launched by subprocess).
    assert (root / "email" / "parser.py").is_file()
    assert (root / "sqlite3" / "dbapi2.py").is_file()
    assert (root / "lib-dynload" / "_sqlite3.cpython-312-darwin.so").is_file()


def test_stdlib_pruning_dynamic_imports_warnings_and_seed_roots(
    tmp_path: Path,
) -> None:
    runtime_dir, root = _stdlib_runtime_tree(tmp_path)
    app_dir = _stdlib_app(
        tmp_path,
        (
            "import importlib\n"
            "importlib.import_module('email.parser')\n"
            "def load(name):\n"
            "    return importlib.import_module(name)\n"
        ),
    )
    site = app_dir / "site-packages"
    _write_test_file(site / "pluginpkg" / "__init__.py", "from .core import run\n")
    _write_test_file(site / "pluginpkg" / "core.py", "import zlib\n")
    hook = tmp_path / "runtime_hook.py"
    _write_test_file(hook, "import sqlite3.dbapi2\n")

    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=app_dir / "src-pywing" / "main.py",
        runtime_hook_paths=(hook,),
        seed_modules=("pluginpkg",),
    )

    assert result.pruned is True
    assert (root / "email" / "parser.py").is_file()
    assert (root / "sqlite3" / "dbapi2.py").is_file()
    assert (root / "lib-dynload" / "_sqlite3.cpython-312-darwin.so").is_file()
    assert (root / "zlib.py").is_file()
    assert any(
        "dynamic import" in warning and "main.py" in warning
        for warning in result.warnings
    )


def test_stdlib_pruning_include_exclude_and_disabled(tmp_path: Path) -> None:
    runtime_dir, root = _stdlib_runtime_tree(tmp_path)
    app_dir = _stdlib_app(tmp_path, "import email.parser\n")
    entry = app_dir / "src-pywing" / "main.py"

    # Explicit exclusion wins over imports, and protected startup entries
    # cannot be excluded. Unknown exclude entries warn.
    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=entry,
        exclude=("email", "encodings", "not_a_module"),
    )
    assert result.pruned is True
    assert not (root / "email").exists()
    assert (root / "encodings" / "utf_8.py").is_file()
    assert any(
        "required for Python startup" in warning for warning in result.warnings
    )
    assert any("does not match" in warning for warning in result.warnings)

    # Explicit include seeds a module/package even if not statically imported.
    runtime_dir2, root2 = _stdlib_runtime_tree(tmp_path / "include")
    app_dir2 = _stdlib_app(tmp_path / "include", "print('ok')\n")
    result2 = stdlib.prune_runtime_stdlib(
        runtime_dir2,
        app_dir=app_dir2,
        entry_path=app_dir2 / "src-pywing" / "main.py",
        include=("sqlite3", "tarfile"),
    )
    assert result2.pruned is True
    assert (root2 / "sqlite3" / "dbapi2.py").is_file()
    assert (root2 / "sqlite3" / "unused.py").is_file()
    assert (root2 / "lib-dynload" / "_sqlite3.cpython-312-darwin.so").is_file()
    assert (root2 / "tarfile.py").is_file()

    runtime_dir3, root3 = _stdlib_runtime_tree(tmp_path / "disabled")
    app_dir3 = _stdlib_app(tmp_path / "disabled")
    result3 = stdlib.prune_runtime_stdlib(
        runtime_dir3,
        app_dir=app_dir3,
        entry_path=app_dir3 / "src-pywing" / "main.py",
        enabled=False,
    )
    assert result3.pruned is False
    assert result3.removed_files == 0
    assert (root3 / "unused_module.py").is_file()
    assert (root3 / "sqlite3" / "unused.py").is_file()

    with pytest.raises(stdlib.StdlibPruneError, match=r"include_stdlib"):
        stdlib.prune_runtime_stdlib(
            runtime_dir,
            app_dir=app_dir,
            entry_path=entry,
            include=("no_such_stdlib_module",),
        )


def test_stdlib_pruning_pyinstaller_style_hooks_and_parse_fallback(
    tmp_path: Path,
) -> None:
    runtime_dir, root = _stdlib_runtime_tree(tmp_path)
    app_dir = _stdlib_app(
        tmp_path, "import pickle\nimport multiprocessing.connection\nimport ast\n"
    )
    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=app_dir / "src-pywing" / "main.py",
    )
    assert result.pruned is True
    assert (root / "pickle.py").is_file()
    assert not (root / "doctest.py").exists()
    assert not (root / "unittest").exists()
    assert (root / "multiprocessing" / "connection.py").is_file()
    assert not (root / "xmlrpc").exists()
    assert not (root / "http").exists()
    assert (root / "ast.py").is_file()
    assert not (root / "argparse.py").exists()

    # A parse failure anywhere in user code aborts pruning without deleting
    # any stdlib files.
    runtime_dir2, root2 = _stdlib_runtime_tree(tmp_path / "broken")
    app_dir2 = _stdlib_app(tmp_path / "broken")
    _write_test_file(app_dir2 / "src-pywing" / "broken.py", "def broken(:\n")
    result2 = stdlib.prune_runtime_stdlib(
        runtime_dir2,
        app_dir=app_dir2,
        entry_path=app_dir2 / "src-pywing" / "main.py",
    )
    assert result2.pruned is False
    assert result2.removed_files == 0
    assert (root2 / "unused_module.py").is_file()
    assert (root2 / "lib-dynload" / "unused_ext.cpython-312-darwin.so").is_file()
    assert any("pruning skipped" in warning for warning in result2.warnings)


def test_stdlib_pruning_windows_lib_and_dlls_layout(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "win-runtime"
    lib = runtime_dir / "Lib"
    dlls = runtime_dir / "DLLs"
    _write_test_file(lib / "json" / "__init__.py", "from .decoder import loads\n")
    _write_test_file(lib / "json" / "decoder.py", "import _json\n")
    _write_test_file(lib / "unused_module.py", "import sys\n")
    _write_test_file(dlls / "_json.cpython-312-win_amd64.pyd", b"json")
    _write_test_file(dlls / "unused_ext.cpython-312-win_amd64.pyd", b"x")
    app_dir = _stdlib_app(tmp_path, "import json\n")

    layout = stdlib.find_stdlib_layout(runtime_dir)
    assert layout is not None
    assert layout.root == lib.resolve()
    assert tuple(dlls.resolve() for _ in [0]) == layout.extension_dirs

    result = stdlib.prune_runtime_stdlib(
        runtime_dir,
        app_dir=app_dir,
        entry_path=app_dir / "src-pywing" / "main.py",
    )
    assert result.pruned is True
    assert (lib / "json" / "decoder.py").is_file()
    assert (dlls / "_json.cpython-312-win_amd64.pyd").is_file()
    assert not (lib / "unused_module.py").exists()
    assert not (dlls / "unused_ext.cpython-312-win_amd64.pyd").exists()


def test_fast_build_prunes_staged_runtime_only(tmp_path: Path, monkeypatch) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    py_dir = runtime_dir / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    _write_test_file(py_dir / "unused_module.py", "import sys\n")
    _write_test_file(py_dir / "json" / "__init__.py", "VALUE = 1\n")
    launcher = _fake_launcher(tmp_path)

    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder, "ensure_host_exe", lambda: launcher)

    bundle = builder.build_fast(project)
    bundled_py = bundle / "runtime" / "lib" / py_dir.name
    assert not (bundled_py / "unused_module.py").exists()
    # The cached runtime is only copied, never pruned in place.
    assert (py_dir / "unused_module.py").is_file()
    assert (py_dir / "json" / "__init__.py").is_file()

def test_fast_build_creates_self_contained_bundle(tmp_path: Path, monkeypatch) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(
        site,
        "demodep",
        files={"demodep.py": "VALUE = 1\n"},
        top_level=["demodep"],
    )
    project_dir = _demo_project(
        tmp_path,
        build_extra='runtime_hooks = ["hooks/before.py"]\n',
        pyproject=(
            '[project]\nname = "demo"\nversion = "0.5.0"\n'
            'dependencies = ["demodep"]\n'
        ),
    )
    hook_path = project_dir / "hooks" / "before.py"
    hook_path.parent.mkdir()
    hook_path.write_text("print('before')\n", encoding="utf-8")
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)

    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(
        builder, "build_windows_launcher", _fake_windows_launcher
    )
    monkeypatch.setattr(builder, "ensure_host_exe", lambda: launcher)

    bundle = builder.build_fast(project)

    assert bundle == (project_dir / "dist" / "demo-fast").resolve()
    assert (bundle / "launcher.conf").read_text(encoding="utf-8") == (
        "entry=src-pywing/main.py\napp=app\n"
    )
    launcher_file = bundle / builder.launcher_filename(project.name)
    assert launcher_file.read_bytes() == b"launcher"
    if os.name != "nt":
        assert launcher_file.stat().st_mode & stat.S_IXUSR
    assert (bundle / "runtime" / "bin" / "python3").is_file()
    assert (bundle / "bootstrap.pyc").is_file()
    assert not (bundle / "bootstrap.py").exists()
    assert "resources" in _pyc_strings(bundle / "bootstrap.pyc")
    assert (bundle / "app" / "pywing.toml").is_file()
    assert (bundle / "app" / "src-pywing" / "main.pyc").is_file()
    assert not (bundle / "app" / "src-pywing" / "main.py").exists()
    assert (bundle / "app" / "src" / "index.html").is_file()
    assert (bundle / "app" / "site-packages" / "pywing" / "__init__.pyc").is_file()
    assert not any((bundle / "app").rglob("*.py"))
    bundled_pywing = bundle / "app" / "site-packages" / "pywing"
    assert not (bundled_pywing / "cli.pyc").exists()
    assert not (bundled_pywing / "devserver.pyc").exists()
    assert not (bundled_pywing / "fastbuild").exists()
    assert not (bundled_pywing / "templates").exists()
    assert not (bundled_pywing / "plugins" / "package_template.pyc").exists()
    for platform_dir in ("mac", "win", "linux"):
        expected = files.platform_package_dir() == platform_dir
        assert (bundled_pywing / "platforms" / platform_dir).is_dir() == expected
    assert (bundle / "app" / "site-packages" / "demodep.pyc").is_file()
    assert (
        bundle / "app" / "site-packages" / "demodep-1.0.dist-info" / "METADATA"
    ).is_file()
    copied_hook = (
        bundle
        / "app"
        / "site-packages"
        / "_pywing"
        / "runtime_hooks"
        / "000_before.pyc"
    )
    assert copied_hook.is_file()
    assert any((bundle / "app" / "src-pywing").rglob("*.pyc"))
    assert not (bundle / "app" / "dist").exists()

    manifest = json.loads((bundle / "build-manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == 1
    assert manifest["app"]["name"] == "demo"
    assert manifest["app"]["version"] == "0.5.0"
    assert manifest["runtime_hooks"] == [
        "_pywing/runtime_hooks/000_before.pyc"
    ]
    packages = {entry["name"]: entry for entry in manifest["packages"]}
    assert "demodep" in packages
    assert any("pyproject.toml" in reason for reason in packages["demodep"]["reasons"])
    assert manifest["files"]
    file_entries = {entry["path"]: entry for entry in manifest["files"]}
    assert "launcher.conf" in file_entries
    assert "app/site-packages/demodep.pyc" in file_entries
    assert not any(path.endswith(".py") for path in file_entries)
    assert not any(path.startswith("runtime/") for path in file_entries)
    assert file_entries["launcher.conf"]["sha256"]

    stale = bundle / "stale.txt"
    stale.write_text("old", encoding="utf-8")
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    builder.build_fast(project)
    assert not stale.exists()


def test_macos_app_rejects_non_icns_icon(tmp_path: Path) -> None:
    project_dir = _demo_project(tmp_path, build_extra='icon = "icon.png"\n')
    icon = project_dir / "icon.png"
    icon.write_bytes(b"png")
    project = load_project(project_dir)
    resources = tmp_path / "Resources"
    resources.mkdir()
    with pytest.raises(RuntimeError, match=r"\.icns"):
        macapp.install_icon(project, project.fast_options, resources)


def test_fast_build_creates_macos_app_bundle(tmp_path: Path, monkeypatch) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(
        site,
        "demodep",
        files={"demodep.py": "VALUE = 1\n"},
        top_level=["demodep"],
    )
    project_dir = _demo_project(
        tmp_path,
        build_extra='icon = "assets/AppIcon.icns"\nbundle = "app"\n',
        pyproject=(
            '[project]\nname = "demo"\nversion = "0.5.0"\n'
            'dependencies = ["demodep"]\n'
        ),
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            'title = "Demo"',
            'title = "Demo"\nbundle_id = "com.example.demo"',
        ),
        encoding="utf-8",
    )
    icon_path = project_dir / "assets" / "AppIcon.icns"
    icon_path.parent.mkdir()
    icon_path.write_bytes(b"icns-fake")
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(
        builder,
        "build_launcher",
        lambda **kwargs: pytest.fail("macOS must use pywing_host, not launcher/main.cpp"),
    )
    monkeypatch.setattr(builder.sys, "platform", "darwin")
    py_dir = runtime_dir / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    (runtime_dir / "lib" / "libpython3.12.dylib").write_bytes(b"libpython")
    assert py_dir.is_dir()

    bundle = builder.build_fast(project, no_sign=True)

    assert bundle == (project_dir / "dist" / "demo.app").resolve()
    contents = bundle / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "demo"
    assert info["CFBundleDisplayName"] == "Demo"
    assert info["CFBundleIdentifier"] == "com.example.demo"
    assert info["CFBundlePackageType"] == "APPL"
    assert info["CFBundleShortVersionString"] == "0.5.0"
    assert info["CFBundleIconFile"] == "AppIcon.icns"
    assert info["LSMinimumSystemVersion"] == "11.0"
    assert info["NSHighResolutionCapable"] is True
    assert (contents / "PkgInfo").read_text(encoding="ascii") == "APPL????"

    launcher_file = contents / "MacOS" / "demo"
    assert launcher_file.read_bytes() == b"pywing-host"
    if os.name != "nt":
        assert launcher_file.stat().st_mode & stat.S_IXUSR
        assert launcher_file.stat().st_mode & stat.S_IXGRP
        assert launcher_file.stat().st_mode & stat.S_IXOTH
    resources = contents / "Resources"
    assert (resources / "launcher.conf").read_text(encoding="utf-8") == (
        "entry=src-pywing/main.py\napp=app\n"
    )
    assert (resources / "bootstrap.pyc").is_file()
    assert not (resources / "bootstrap.py").exists()
    assert (resources / "runtime" / "bin" / "python3").is_file()
    assert (resources / "runtime" / "lib" / "libpython3.12.dylib").is_file()
    assert (resources / "app" / "pywing.toml").is_file()
    assert (resources / "app" / "site-packages" / "pywing" / "__init__.pyc").is_file()
    mac_bin = resources / "app" / "site-packages" / "pywing" / "platforms" / "mac" / "bin"
    assert (mac_bin / "pywing_native.dylib").is_file()
    assert not list(mac_bin.glob("pywing-launcher*"))
    assert not (mac_bin / "pywing_host").exists()
    assert (resources / "app" / "site-packages" / "demodep.pyc").is_file()
    assert (resources / "AppIcon.icns").read_bytes() == b"icns-fake"

    manifest = json.loads(
        (resources / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["layout"] == "macos_app"
    assert manifest["signing"]["enabled"] is False
    assert manifest["runtime"]["path"] == "Contents/Resources/runtime"
    paths = {entry["path"] for entry in manifest["files"]}
    assert "Contents/MacOS/demo" in paths
    assert "Contents/Info.plist" in paths
    assert "Contents/Resources/AppIcon.icns" in paths
    assert "Contents/Resources/app/site-packages/demodep.pyc" in paths
    assert not any(path.startswith("Contents/Resources/runtime/") for path in paths)
    assert "Contents/Resources/build-manifest.json" not in paths


def test_precompile_rejects_runtime_python_mismatch(tmp_path: Path) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    mismatch = "3.11" if sys.version_info[:2] != (3, 11) else "3.10"
    runtime_dir = _fake_runtime(tmp_path, python_series=mismatch)
    with pytest.raises(RuntimeError, match="does not match"):
        builder._precompile(app_dir, runtime_dir, log=None)


def test_fast_build_requires_frontend_assets(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path, frontend_dist="missing")
    toml_path = project_dir / "pywing.toml"
    text = toml_path.read_text(encoding="utf-8")
    toml_path.write_text(text.replace("[app]", '[app]\nui = "web"', 1), encoding="utf-8")
    project = load_project(project_dir)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: pytest.fail("should not run")
    )
    with pytest.raises(RuntimeError, match="frontend assets not found"):
        builder.build_fast(project)


def test_cli_fast_calls_fast_builder(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "file.bin").write_bytes(b"x" * 1024)
    calls: list[str] = []

    def fake_build(project, **kwargs):
        calls.append(project.name)
        return bundle

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    result = CliRunner().invoke(main, ["build", "--path", str(project_dir)])
    assert result.exit_code == 0, result.output
    assert calls == ["demo"]
    assert "Built" in result.output
    assert str(bundle) in result.output


def test_cli_fast_passes_app_bundle_flag(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path)
    bundle = tmp_path / "demo.app"
    bundle.mkdir()
    (bundle / "file.bin").write_bytes(b"x" * 1024)
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return bundle

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(project_dir), "--bundle", "app"],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == "app"
    assert calls[0]["no_sign"] is False
    assert "Built" in result.output
    assert str(bundle) in result.output


@pytest.mark.parametrize("fmt", ["dmg", "zip"])
def test_cli_fast_passes_outer_bundle_format(
    tmp_path: Path, monkeypatch, fmt: str
) -> None:
    project_dir = _demo_project(tmp_path)
    artifact = tmp_path / f"demo.{fmt}"
    artifact.write_bytes(b"x" * 2048)
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return artifact

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(project_dir), "--bundle", fmt],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == fmt
    assert "Built" in result.output
    assert str(artifact) in result.output

@pytest.mark.parametrize("fmt", ["app", "dmg", "zip"])
def test_cli_fast_uses_configured_bundle_format(
    tmp_path: Path, monkeypatch, fmt: str
) -> None:
    project_dir = _demo_project(tmp_path, build_extra=f'bundle = "{fmt}"\n')
    artifact = tmp_path / f"demo.{fmt}"
    artifact.write_bytes(b"x")
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return artifact

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main, ["build", "--path", str(project_dir)]
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == fmt
    assert "Built" in result.output


def test_cli_fast_bundle_flag_overrides_configured_bundle(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path, build_extra='bundle = "dmg"\n')
    artifact = tmp_path / "demo.app"
    artifact.mkdir()
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return artifact

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(project_dir), "--bundle", "app"],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == "app"

def test_cli_fast_passes_no_sign(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path)
    bundle = tmp_path / "demo.app"
    bundle.mkdir()
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return bundle

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main,
        [
            "build",
            "--path",
            str(project_dir),
            "--bundle",
            "app",
            "--no-sign",
        ],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["no_sign"] is True


def _shell_command(*parts: str) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(list(parts))
    return shlex.join(parts)


def test_project_parses_distribution_build_options(tmp_path: Path) -> None:
    external = tmp_path / "shared"
    external.mkdir()
    project_dir = _demo_project(
        tmp_path,
        build_extra=(
            'files = ["./src-pywing/**", "pywing.toml", "src/index.html", '
            '"!src/secret/**"]\n'
            "extra_resources = [\n"
            '  "assets",\n'
            f'  {{ source = {json.dumps(str(external))}, '
            'destination = "vendor/shared" },\n'
            "]\n"
            'after_pack = "echo pack"\n'
            'after_sign = ["echo sign1", "echo sign2"]\n'
            'artifact_name = "{name}-{version}-{platform}-{arch}"\n'
            'bundle = "dmg"\n'
            "sign = false\n"
            'signing_identity = "Developer ID Application: Demo"\n'
            "hardened_runtime = true\n"
            'entitlements = "build/entitlements.plist"\n'
            "notarize = true\n"
            'notarize_keychain_profile = "demo-notary"\n'
        ),
    )
    project = load_project(project_dir)
    options = project.fast_options
    assert options.files == (
        "src-pywing/**",
        "pywing.toml",
        "src/index.html",
        "!src/secret/**",
    )
    assert options.extra_resources == (
        ExtraResource(
            source=(project_dir / "assets").resolve(), destination="assets"
        ),
        ExtraResource(source=external.resolve(), destination="vendor/shared"),
    )
    assert options.after_pack == ("echo pack",)
    assert options.after_sign == ("echo sign1", "echo sign2")
    assert options.artifact_name == "{name}-{version}-{platform}-{arch}"
    assert options.bundle == "dmg"
    assert options.sign is False
    assert options.signing_identity == "Developer ID Application: Demo"
    assert options.hardened_runtime is True
    assert options.entitlements == (project_dir / "build" / "entitlements.plist").resolve()
    assert options.notarize is True
    assert options.notarize_keychain_profile == "demo-notary"


@pytest.mark.parametrize(
    ("extra", "match"),
    [
        ('files = ["../evil"]\n', r"\[build\]\.files pattern is unsafe"),
        ('files = ["/abs"]\n', r"\[build\]\.files pattern must be relative"),
        ('files = ["!"]\n', r"\[build\]\.files patterns must not be empty"),
        (
            'extra_resources = "."\n',
            r"\[build\]\.extra_resources must be a list",
        ),
        (
            'extra_resources = [{source = "x", destination = "../evil"}]\n',
            r"destination is unsafe",
        ),
        (
            'extra_resources = [{source = ".", destination = "x"}]\n',
            r"source must not be the project root",
        ),
        (
            'extra_resources = [{source = "x", bogus = 1}]\n',
            r"unknown key",
        ),
        (
            'after_pack = 123\n',
            r"\[build\]\.after_pack",
        ),
        ('sign = "yes"\n', r"\[build\]\.sign must be a boolean"),
        (
            'bundle = "exe"\n',
            r"\[build\]\.bundle must be one of",
        ),
        (
            'bundle = ""\n',
            r"\[build\]\.bundle must be a non-empty string",
        ),
        (
            "bundle = 123\n",
            r"\[build\]\.bundle must be a non-empty string",
        ),
        (
            'hardened_runtime = "yes"\n',
            r"\[build\]\.hardened_runtime must be a boolean",
        ),
        (
            'signing_identity = ""\n',
            r"\[build\]\.signing_identity must be a non-empty string",
        ),
        (
            'entitlements = ""\n',
            r"\[build\]\.entitlements must be a non-empty string",
        ),
        (
            'notarize = "yes"\n',
            r"\[build\]\.notarize must be a boolean",
        ),
        (
            'notarize_keychain_profile = ""\n',
            r"\[build\]\.notarize_keychain_profile must be a non-empty string",
        ),
        (
            'publisher = ""\n',
            r"\[build\]\.publisher must be a non-empty string",
        ),
        (
            "publisher = 123\n",
            r"\[build\]\.publisher must be a non-empty string",
        ),
        (
            'artifact_name = "{name}-{bogus}"\n',
            r"unknown placeholder",
        ),
        ('artifact_name = "a/b"\n', r"must not contain path separators"),
        (
            'artifact_name = "{name!r}"\n',
            r"does not support format specs or conversions",
        ),
    ],
)
def test_project_rejects_invalid_distribution_options(
    tmp_path: Path, extra: str, match: str
) -> None:
    project_dir = _demo_project(tmp_path, build_extra=extra)
    with pytest.raises(ValueError, match=match):
        load_project(project_dir)


def test_file_patterns_and_globs(tmp_path: Path) -> None:
    assert files.match_file_pattern("src/main.js", "src/**")
    assert files.match_file_pattern("assets/logo.png", "assets")
    assert files.match_file_pattern("a/b/c.py", "**/*.py")
    assert not files.match_file_pattern("src/main.js", "src/*.css")
    assert files.file_selected("dist/app.js", ["**", "!dist/**"]) is False
    assert files.file_selected("src/a.py", ["!dist/**"]) is True

    project_dir = _demo_project(
        tmp_path,
        source_files={
            "src-pywing/keep.py": "KEEP = 1\n",
            "src-pywing/secret.py": "SECRET = 1\n",
            "notes.txt": "excluded\n",
        },
        build_extra=(
            'files = ["src-pywing/**", "pywing.toml", "src/index.html", '
            '"!src-pywing/secret.py"]\n'
        ),
    )
    project = load_project(project_dir)
    destination = tmp_path / "selected"
    selected = files.copy_project_tree(
        project, destination, project.fast_options.files
    )
    assert selected == [
        "pywing.toml",
        "src-pywing/keep.py",
        "src-pywing/main.py",
        "src/index.html",
    ]
    assert (destination / "src-pywing" / "keep.py").is_file()
    assert not (destination / "src-pywing" / "secret.py").exists()
    assert not (destination / "notes.txt").exists()

    bad_dir = _demo_project(
        tmp_path / "bad",
        build_extra='files = ["src-pywing/main.py"]\n',
    )
    bad_project = load_project(bad_dir)
    with pytest.raises(RuntimeError, match=r"excludes required file"):
        files.copy_project_tree(
            bad_project, tmp_path / "bad-selected", bad_project.fast_options.files
        )


def test_extra_resources_reject_reserved_and_conflicts(tmp_path: Path) -> None:
    source = tmp_path / "source.txt"
    source.write_text("value", encoding="utf-8")
    with pytest.raises(RuntimeError, match="collides with a bundle internal path"):
        files.copy_extra_resources(
            [ExtraResource(source, "app/injected.txt")],
            tmp_path / "resources",
            reserved_names={"app"},
        )
    with pytest.raises(RuntimeError, match="destination conflict"):
        files.copy_extra_resources(
            [
                ExtraResource(source, "docs/value.txt"),
                ExtraResource(source, "docs/value.txt"),
            ],
            tmp_path / "conflict",
        )
    with pytest.raises(RuntimeError, match="source not found"):
        files.copy_extra_resources(
            [ExtraResource(tmp_path / "missing", "missing")],
            tmp_path / "missing-resources",
        )


def test_fast_build_extra_resources_hooks_and_versioned_name(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "1.2.0"\n',
        source_files={
            "assets/logo.txt": "logo",
            "data/keep.txt": "keep",
            "notes.txt": "excluded",
        },
    )
    hook_script = project_dir / "hooks" / "record.py"
    hook_script.parent.mkdir()
    hook_script.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "phase = sys.argv[1]\n"
        "bundle = Path(os.environ['PYWING_BUNDLE_DIR'])\n"
        "record = {\n"
        "    'phase': phase,\n"
        "    'bundle_name': bundle.name,\n"
        "    'format': os.environ['PYWING_BUNDLE_FORMAT'],\n"
        "    'layout': os.environ['PYWING_BUNDLE_LAYOUT'],\n"
        "    'app': os.environ['PYWING_APP_NAME'],\n"
        "    'version': os.environ['PYWING_APP_VERSION'],\n"
        "    'cwd': os.getcwd(),\n"
        "}\n"
        "log = Path('hook-log.json')\n"
        "records = json.loads(log.read_text()) if log.exists() else []\n"
        "records.append(record)\n"
        "log.write_text(json.dumps(records))\n"
        "(bundle / f'hook-{phase}.txt').write_text(phase)\n",
        encoding="utf-8",
    )
    pack_cmd = _shell_command(sys.executable, str(hook_script), "after_pack")
    sign_cmd = _shell_command(sys.executable, str(hook_script), "after_sign")
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + 'files = ["src-pywing/**", "pywing.toml", "src/index.html"]\n'
        + 'extra_resources = ["assets", { source = "data/keep.txt", '
        + 'destination = "docs/keep.txt" }]\n'
        + f"after_pack = {json.dumps(pack_cmd)}\n"
        + f"after_sign = {json.dumps(sign_cmd)}\n"
        + 'artifact_name = "{name}-{version}-{platform}-{arch}"\n',
        encoding="utf-8",
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder, "_platform_token", lambda: "macos")
    monkeypatch.setattr(builder, "_arch_token", lambda: "arm64")

    bundle = builder.build_fast(project)

    assert bundle == (project_dir / "dist" / "demo-1.2.0-macos-arm64").resolve()
    assert (bundle / "resources" / "assets" / "logo.txt").read_text() == "logo"
    assert (
        bundle / "resources" / "docs" / "keep.txt"
    ).read_text() == "keep"
    assert not (bundle / "app" / "notes.txt").exists()
    assert not (bundle / "app" / "assets").exists()
    assert (bundle / "hook-after_pack.txt").read_text() == "after_pack"
    assert (bundle / "hook-after_sign.txt").read_text() == "after_sign"
    assert (bundle / "bootstrap.pyc").is_file()
    assert "resources" in _pyc_strings(bundle / "bootstrap.pyc")

    records = json.loads((project_dir / "hook-log.json").read_text())
    assert [record["phase"] for record in records] == [
        "after_pack",
        "after_sign",
    ]
    for record in records:
        assert record["bundle_name"] == "demo-1.2.0-macos-arm64"
        assert record["format"] == "dir"
        assert record["layout"] == "directory"
        assert record["app"] == "demo"
        assert record["version"] == "1.2.0"
        assert Path(record["cwd"]).resolve() == project_dir.resolve()

    manifest = json.loads(
        (bundle / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["resources"] == {
        "path": "resources",
        "extra": [
            {"source": "assets", "destination": "assets"},
            {"source": "data/keep.txt", "destination": "docs/keep.txt"},
        ],
    }
    paths = {entry["path"] for entry in manifest["files"]}
    assert "resources/assets/logo.txt" in paths
    assert "resources/docs/keep.txt" in paths
    assert "hook-after_pack.txt" in paths
    assert "app/notes.txt" not in paths
    assert not list((project_dir / "dist").glob(".pywing-build-*"))

    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            json.dumps(pack_cmd), json.dumps(
                _shell_command(sys.executable, "-c", "raise SystemExit(9)")
            )
        ),
        encoding="utf-8",
    )
    failing_project = load_project(project_dir)
    with pytest.raises(RuntimeError, match="after_pack hook failed with exit code 9"):
        builder.build_fast(failing_project)
    assert bundle.is_dir()
    assert not list((project_dir / "dist").glob(".pywing-build-*"))


def test_macos_app_extra_resources_and_artifact_name(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "2.0.0"\n',
        source_files={"assets/logo.txt": "logo"},
        build_extra=(
            'extra_resources = ["assets"]\n'
            'artifact_name = "{name}-{version}-{format}"\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder.sys, "platform", "darwin")

    bundle = builder.build_fast(project, app_bundle=True, no_sign=True)

    assert bundle == (project_dir / "dist" / "demo-2.0.0-app.app").resolve()
    resources = bundle / "Contents" / "Resources"
    assert (resources / "assets" / "logo.txt").read_text() == "logo"
    assert (resources / "runtime" / "bin" / "python3").is_file()
    assert (resources / "app" / "site-packages" / "pywing" / "__init__.pyc").is_file()
    assert (resources / "bootstrap.pyc").is_file()
    assert not (resources / "bootstrap.py").exists()
    assert "." in _pyc_strings(resources / "bootstrap.pyc")
    manifest = json.loads(
        (resources / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["resources"] == {
        "path": "Contents/Resources",
        "extra": [{"source": "assets", "destination": "assets"}],
    }
    paths = {entry["path"] for entry in manifest["files"]}
    assert "Contents/Resources/assets/logo.txt" in paths
    assert not any(path.startswith("Contents/Resources/runtime/") for path in paths)


def test_artifact_name_handles_app_suffix(tmp_path: Path) -> None:
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "0.9.0"\n',
        build_extra='artifact_name = "{name}-{version}.app"\n',
    )
    project = load_project(project_dir)
    assert (
        builder.render_artifact_name(project, project.fast_options, app_bundle=True)
        == "demo-0.9.0.app"
    )


def test_artifact_names_for_dmg_zip_and_defaults(tmp_path: Path) -> None:
    project_dir = _demo_project(
        tmp_path / "versioned",
        pyproject='[project]\nname = "demo"\nversion = "1.3.0"\n',
        build_extra='artifact_name = "{name}-{version}-{format}"\n',
    )
    project = load_project(project_dir)
    options = project.fast_options
    assert builder.render_artifact_name(project, options, app_bundle=True) == (
        "demo-1.3.0-app.app"
    )
    assert builder.render_artifact_name(project, options, output_format="dmg") == (
        "demo-1.3.0-dmg.dmg"
    )
    assert builder.render_artifact_name(project, options, output_format="zip") == (
        "demo-1.3.0-zip.zip"
    )
    assert builder.render_artifact_name(
        project, options, output_format="installer"
    ) == "demo-1.3.0-installer.exe"

    default_dir = _demo_project(tmp_path / "default")
    default_project = load_project(default_dir)
    default_options = default_project.fast_options
    assert builder.render_artifact_name(default_project, default_options) == (
        "demo-fast"
    )
    assert builder.render_artifact_name(default_project, default_options, app_bundle=True) == (
        "demo.app"
    )
    assert builder.render_artifact_name(default_project, default_options, output_format="dmg") == (
        "demo.dmg"
    )
    assert builder.render_artifact_name(default_project, default_options, output_format="zip") == (
        "demo.zip"
    )
    assert builder.render_artifact_name(
        default_project, default_options, output_format="installer"
    ) == "demo-setup.exe"


def test_packager_create_zip_uses_ditto(tmp_path: Path, monkeypatch) -> None:
    app = tmp_path / "Demo.app"
    app.mkdir()
    output = tmp_path / "out" / "Demo.zip"
    calls = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs))
        output.write_bytes(b"zip")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(packager.subprocess, "run", fake_run)
    result = packager.create_zip(app, output)
    assert result == output
    assert calls[0][0] == [
        "ditto",
        "-c",
        "-k",
        "--keepParent",
        "--sequesterRsrc",
        str(app),
        str(output),
    ]
    assert calls[0][1]["capture_output"] is True


def test_packager_create_dmg_layout_and_command(tmp_path: Path, monkeypatch) -> None:
    app = tmp_path / "Demo.app"
    contents = app / "Contents"
    contents.mkdir(parents=True)
    (contents / "Info.plist").write_text("<plist/>", encoding="utf-8")
    _symlink_or_skip(contents / "link", "Info.plist")
    output = tmp_path / "out" / "Demo.dmg"
    staging = tmp_path / ".dmg-src"
    calls = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs))
        source = Path(command[command.index("-srcfolder") + 1])
        assert source == staging
        assert (source / "Demo.app" / "Contents" / "Info.plist").read_text() == "<plist/>"
        assert (source / "Demo.app" / "Contents" / "link").is_symlink()
        assert (source / "Applications").is_symlink()
        assert os.readlink(source / "Applications") == "/Applications"
        output.write_bytes(b"dmg")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(packager.subprocess, "run", fake_run)
    result = packager.create_dmg(
        app,
        output,
        volume_name="Demo App",
        staging_dir=staging,
    )
    assert result == output
    assert not staging.exists()
    assert calls[0][0] == [
        "hdiutil",
        "create",
        "-volname",
        "Demo App",
        "-srcfolder",
        str(staging),
        "-ov",
        "-fs",
        "HFS+",
        "-format",
        "UDZO",
        str(output),
    ]
    assert calls[0][1]["capture_output"] is True


def test_packager_create_dmg_reports_failure_and_cleans_source(
    tmp_path: Path, monkeypatch
) -> None:
    app = tmp_path / "Demo.app"
    app.mkdir()
    _symlink_or_skip(tmp_path / "symlink-probe", "target")
    output = tmp_path / "Demo.dmg"
    staging = tmp_path / ".dmg-src"

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "hdiutil: create failed")

    monkeypatch.setattr(packager.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="hdiutil: create failed"):
        packager.create_dmg(
            app, output, volume_name="Demo", staging_dir=staging
        )
    assert not staging.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="requires macOS tools")
def test_packager_real_zip_and_dmg(tmp_path: Path) -> None:
    app = tmp_path / "Tiny.app"
    contents = app / "Contents"
    contents.mkdir(parents=True)
    (contents / "Info.plist").write_text("<plist/>", encoding="utf-8")
    helper = contents / "helper"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    (contents / "link").symlink_to("Info.plist")

    zip_path = packager.create_zip(app, tmp_path / "out" / "Tiny.zip")
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
    assert "Tiny.app/Contents/Info.plist" in names
    assert "Tiny.app/Contents/helper" in names

    dmg_path = packager.create_dmg(
        app,
        tmp_path / "out" / "Tiny.dmg",
        volume_name="Tiny App",
        staging_dir=tmp_path / ".dmg-src",
    )
    assert dmg_path.is_file() and dmg_path.stat().st_size > 0
    verify = subprocess.run(
        ["hdiutil", "verify", str(dmg_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify.returncode == 0, verify.stderr
    assert not (tmp_path / ".dmg-src").exists()


def test_resources_path_env_override_and_dev_project(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("PYWING_RESOURCES_DIR", raising=False)
    assert resources_path() == project_dir.resolve()

    override = tmp_path / "custom-resources"
    monkeypatch.setenv("PYWING_RESOURCES_DIR", str(override))
    assert resources_path() == override.resolve()


def test_signing_config_resolution(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("APPLE_SIGNING_IDENTITY", raising=False)
    project_dir = _demo_project(tmp_path / "default")
    project = load_project(project_dir)

    config = signing.resolve_signing_config(project.fast_options, app_bundle=True)
    assert config == signing.SigningConfig(
        enabled=True,
        identity="-",
        hardened_runtime=False,
        entitlements=None,
    )
    assert (
        signing.resolve_signing_config(
            project.fast_options, app_bundle=True, no_sign=True
        ).enabled
        is False
    )
    assert (
        signing.resolve_signing_config(project.fast_options, app_bundle=False).enabled
        is False
    )

    named_dir = _demo_project(
        tmp_path / "named",
        build_extra='signing_identity = "Developer ID Application: Demo"\n',
    )
    named = load_project(named_dir)
    named_config = signing.resolve_signing_config(named.fast_options, app_bundle=True)
    assert named_config.identity == "Developer ID Application: Demo"
    assert named_config.hardened_runtime is True

    hard_off_dir = _demo_project(
        tmp_path / "hard-off",
        build_extra='signing_identity = "Named"\nhardened_runtime = false\n',
    )
    hard_off = load_project(hard_off_dir)
    config = signing.resolve_signing_config(hard_off.fast_options, app_bundle=True)
    assert config.hardened_runtime is False

    hard_on_dir = _demo_project(
        tmp_path / "hard-on",
        build_extra='hardened_runtime = true\nentitlements = "ent.plist"\n',
    )
    entitlements = hard_on_dir / "ent.plist"
    entitlements.write_text("<plist/>", encoding="utf-8")
    hard_on = load_project(hard_on_dir)
    config = signing.resolve_signing_config(hard_on.fast_options, app_bundle=True)
    assert config.identity == "-"
    assert config.hardened_runtime is True
    assert config.entitlements == entitlements.resolve()
    assert signing.signing_manifest_entry(config, project_root=hard_on_dir) == {
        "enabled": True,
        "identity": "-",
        "ad_hoc": True,
        "hardened_runtime": True,
        "entitlements": "ent.plist",
    }

    monkeypatch.setenv("APPLE_SIGNING_IDENTITY", "Env Identity")
    config = signing.resolve_signing_config(hard_off.fast_options, app_bundle=True)
    assert config.identity == "Env Identity"
    assert config.hardened_runtime is False
    config = signing.resolve_signing_config(named.fast_options, app_bundle=True)
    assert config.identity == "Env Identity"
    assert config.hardened_runtime is True

    monkeypatch.setenv("APPLE_SIGNING_IDENTITY", "-")
    config = signing.resolve_signing_config(named.fast_options, app_bundle=True)
    assert config.identity == "-"
    assert config.hardened_runtime is False


def test_signing_requires_entitlements_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("APPLE_SIGNING_IDENTITY", raising=False)
    project_dir = _demo_project(
        tmp_path, build_extra='entitlements = "missing.plist"\n'
    )
    project = load_project(project_dir)
    with pytest.raises(RuntimeError, match="entitlements file not found"):
        signing.resolve_signing_config(project.fast_options, app_bundle=True)


def _clear_notarization_env(monkeypatch) -> None:
    for name in (
        notarize.NOTARY_KEYCHAIN_PROFILE_ENV,
        notarize.NOTARY_APPLE_ID_ENV,
        notarize.NOTARY_TEAM_ID_ENV,
        notarize.NOTARY_PASSWORD_ENV,
    ):
        monkeypatch.delenv(name, raising=False)


def test_notarization_config_resolution(tmp_path: Path, monkeypatch) -> None:
    _clear_notarization_env(monkeypatch)
    monkeypatch.delenv("APPLE_SIGNING_IDENTITY", raising=False)

    default_project = load_project(_demo_project(tmp_path / "default"))
    default_signing = signing.resolve_signing_config(
        default_project.fast_options, app_bundle=True
    )
    assert notarize.resolve_notarization_config(
        default_project.fast_options, default_signing, app_bundle=True
    ) == notarize.NotarizationConfig()

    named_dir = _demo_project(
        tmp_path / "named",
        build_extra=(
            "notarize = true\n"
            'signing_identity = "Developer ID Application: Demo"\n'
            'notarize_keychain_profile = "config-profile"\n'
        ),
    )
    named_project = load_project(named_dir)
    named_signing = signing.resolve_signing_config(
        named_project.fast_options, app_bundle=True
    )
    assert notarize.resolve_notarization_config(
        named_project.fast_options, named_signing, app_bundle=False
    ) == notarize.NotarizationConfig()
    assert notarize.resolve_notarization_config(
        named_project.fast_options,
        named_signing,
        app_bundle=True,
        no_sign=True,
    ) == notarize.NotarizationConfig()

    adhoc_project = load_project(
        _demo_project(tmp_path / "adhoc", build_extra="notarize = true\n")
    )
    adhoc_signing = signing.resolve_signing_config(
        adhoc_project.fast_options, app_bundle=True
    )
    with pytest.raises(RuntimeError, match="named Developer ID"):
        notarize.resolve_notarization_config(
            adhoc_project.fast_options, adhoc_signing, app_bundle=True
        )

    unsigned_project = load_project(
        _demo_project(
            tmp_path / "unsigned",
            build_extra="notarize = true\nsign = false\n",
        )
    )
    unsigned_signing = signing.resolve_signing_config(
        unsigned_project.fast_options, app_bundle=True
    )
    with pytest.raises(RuntimeError, match="requires code signing"):
        notarize.resolve_notarization_config(
            unsigned_project.fast_options, unsigned_signing, app_bundle=True
        )

    config = notarize.resolve_notarization_config(
        named_project.fast_options, named_signing, app_bundle=True
    )
    assert config == notarize.NotarizationConfig(
        enabled=True, keychain_profile="config-profile"
    )
    monkeypatch.setenv(notarize.NOTARY_KEYCHAIN_PROFILE_ENV, "env-profile")
    config = notarize.resolve_notarization_config(
        named_project.fast_options, named_signing, app_bundle=True
    )
    assert config == notarize.NotarizationConfig(
        enabled=True, keychain_profile="env-profile"
    )
    assert notarize.notarization_manifest_entry(config, target="app") == {
        "enabled": True,
        "credentials": "keychain_profile",
        "target": "app",
    }

    monkeypatch.delenv(notarize.NOTARY_KEYCHAIN_PROFILE_ENV)
    apple_project = load_project(
        _demo_project(
            tmp_path / "apple",
            build_extra=(
                "notarize = true\n"
                'signing_identity = "Developer ID Application: Demo"\n'
            ),
        )
    )
    apple_signing = signing.resolve_signing_config(
        apple_project.fast_options, app_bundle=True
    )
    with pytest.raises(RuntimeError, match="notarization credentials not configured"):
        notarize.resolve_notarization_config(
            apple_project.fast_options, apple_signing, app_bundle=True
        )
    monkeypatch.setenv(notarize.NOTARY_APPLE_ID_ENV, "dev@example.com")
    monkeypatch.setenv(notarize.NOTARY_TEAM_ID_ENV, "TEAM123")
    with pytest.raises(RuntimeError, match="notarization credentials not configured"):
        notarize.resolve_notarization_config(
            apple_project.fast_options, apple_signing, app_bundle=True
        )
    monkeypatch.setenv(notarize.NOTARY_PASSWORD_ENV, "app-specific-password")
    config = notarize.resolve_notarization_config(
        apple_project.fast_options, apple_signing, app_bundle=True
    )
    assert config == notarize.NotarizationConfig(
        enabled=True,
        apple_id="dev@example.com",
        team_id="TEAM123",
        password="app-specific-password",
    )
    assert "app-specific-password" not in repr(config)
    assert notarize.notarization_manifest_entry(config, target="dmg") == {
        "enabled": True,
        "credentials": "apple_id",
        "target": "dmg",
    }
    assert notarize.notarization_manifest_entry(
        notarize.NotarizationConfig()
    ) == {
        "enabled": False,
        "credentials": None,
        "target": None,
    }


def test_notarize_file_with_keychain_profile(tmp_path: Path, monkeypatch) -> None:
    archive = tmp_path / "Demo.app.zip"
    archive.write_bytes(b"zip")
    calls = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs))
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(
                {
                    "status": "Accepted",
                    "id": "sub-123",
                    "message": "Processing complete",
                }
            ),
            "",
        )

    monkeypatch.setattr(notarize.subprocess, "run", fake_run)
    config = notarize.NotarizationConfig(
        enabled=True, keychain_profile="demo-profile"
    )
    messages: list[str] = []
    assert (
        notarize.notarize_file(archive, config, log=messages.append) == "sub-123"
    )
    assert calls == [
        (
            [
                "xcrun",
                "notarytool",
                "submit",
                str(archive),
                "--wait",
                "--output-format",
                "json",
                "--keychain-profile",
                "demo-profile",
            ],
            {"capture_output": True, "text": True, "check": False},
        )
    ]
    assert any("notarization accepted: sub-123" in message for message in messages)
    assert notarize.notarize_file(archive, notarize.NotarizationConfig()) == ""
    assert len(calls) == 1


def test_notarize_file_apple_credentials_failure_redacts_password(
    tmp_path: Path, monkeypatch
) -> None:
    archive = tmp_path / "Demo.dmg"
    archive.write_bytes(b"dmg")
    secret = "super-secret-password"
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))
        return subprocess.CompletedProcess(
            command, 1, "", f"authentication failed for {secret}"
        )

    monkeypatch.setattr(notarize.subprocess, "run", fake_run)
    config = notarize.NotarizationConfig(
        enabled=True,
        apple_id="dev@example.com",
        team_id="TEAM123",
        password=secret,
    )
    with pytest.raises(RuntimeError) as excinfo:
        notarize.notarize_file(archive, config)
    assert calls == [
        [
            "xcrun",
            "notarytool",
            "submit",
            str(archive),
            "--wait",
            "--output-format",
            "json",
            "--apple-id",
            "dev@example.com",
            "--team-id",
            "TEAM123",
            "--password",
            secret,
        ]
    ]
    message = str(excinfo.value)
    assert secret not in message
    assert "authentication failed for ***" in message


def test_notarize_file_rejects_invalid_or_unexpected_output(
    tmp_path: Path, monkeypatch
) -> None:
    archive = tmp_path / "Demo.dmg"
    archive.write_bytes(b"dmg")
    config = notarize.NotarizationConfig(enabled=True, keychain_profile="p")

    def invalid_run(command, **kwargs):
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(
                {
                    "status": "Invalid",
                    "id": "sub-bad",
                    "message": "Processing complete",
                }
            ),
            "",
        )

    monkeypatch.setattr(notarize.subprocess, "run", invalid_run)
    with pytest.raises(RuntimeError, match=r"not accepted.*Invalid.*sub-bad"):
        notarize.notarize_file(archive, config)

    monkeypatch.setattr(
        notarize.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, "not-json", ""
        ),
    )
    with pytest.raises(RuntimeError, match="unexpected notarytool output"):
        notarize.notarize_file(archive, config)


def test_staple_artifact_runs_staple_and_validate(
    tmp_path: Path, monkeypatch
) -> None:
    target = tmp_path / "Demo.dmg"
    target.write_bytes(b"dmg")
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(notarize.subprocess, "run", fake_run)
    messages: list[str] = []
    notarize.staple_artifact(target, log=messages.append)
    assert calls == [
        ["xcrun", "stapler", "staple", str(target)],
        ["xcrun", "stapler", "validate", str(target)],
    ]
    assert any("stapled and validated" in message for message in messages)

    def failing_validate(command, **kwargs):
        if "validate" in command:
            return subprocess.CompletedProcess(command, 1, "", "ticket missing")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(notarize.subprocess, "run", failing_validate)
    with pytest.raises(RuntimeError, match="ticket missing"):
        notarize.staple_artifact(target)


def test_notarize_macos_app_archives_submits_and_cleans(
    tmp_path: Path, monkeypatch
) -> None:
    app = tmp_path / "Demo.app"
    app.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    events = []

    def fake_create_zip(app_dir, output_path, *, log=None):
        events.append(("zip", app_dir, output_path))
        output_path.write_bytes(b"zip")
        return output_path

    def fake_submit(path, config, *, log=None):
        events.append(("submit", path, path.is_file()))
        return "sub-1"

    monkeypatch.setattr(notarize, "create_zip", fake_create_zip)
    monkeypatch.setattr(notarize, "notarize_file", fake_submit)
    config = notarize.NotarizationConfig(enabled=True, keychain_profile="p")
    assert notarize.notarize_macos_app(app, config, work_dir=work) == "sub-1"
    assert [event[0] for event in events] == ["zip", "submit"]
    archive = events[0][2]
    assert archive == work / "Demo.app.zip"
    assert events[1][1] == archive
    assert events[1][2] is True
    assert not archive.exists()

    events.clear()
    assert (
        notarize.notarize_macos_app(
            app, notarize.NotarizationConfig(), work_dir=work
        )
        == ""
    )
    assert events == []

    def failing_submit(path, config, *, log=None):
        assert path.is_file()
        raise RuntimeError("rejected")

    monkeypatch.setattr(notarize, "notarize_file", failing_submit)
    with pytest.raises(RuntimeError, match="rejected"):
        notarize.notarize_macos_app(app, config, work_dir=work)
    assert not (work / "Demo.app.zip").exists()


def _write_fake_app(tmp_path: Path):
    app = tmp_path / "Demo.app"
    contents = app / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    (resources / "runtime" / "bin").mkdir(parents=True)
    (resources / "app").mkdir(parents=True)
    macos.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(
        plistlib.dumps({"CFBundleExecutable": "demo"})
    )
    macho = b"\xcf\xfa\xed\xfe" + b"\x00" * 4
    main = macos / "demo"
    main.write_bytes(macho)
    deep = resources / "runtime" / "bin" / "python3.12"
    deep.write_bytes(macho)
    shallow = resources / "app" / "ext.so"
    shallow.write_bytes(macho)
    _symlink_or_skip(resources / "runtime" / "bin" / "python3", "python3.12")
    (resources / "data.txt").write_text("data", encoding="utf-8")
    return app, main, deep, shallow


def test_sign_macos_app_inside_out_and_verify(tmp_path: Path, monkeypatch) -> None:
    app, main, deep, shallow = _write_fake_app(tmp_path)
    assert signing.find_signable_binaries(app) == [deep, shallow]
    entitlements = tmp_path / "entitlements.plist"
    entitlements.write_text("<plist/>", encoding="utf-8")
    calls: list[tuple[list[str], dict]] = []

    def fake_run(command, **kwargs):
        calls.append((list(command), kwargs))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(signing.subprocess, "run", fake_run)
    config = signing.SigningConfig(
        enabled=True,
        identity="Developer ID Application: Demo",
        hardened_runtime=True,
        entitlements=entitlements,
    )
    messages: list[str] = []
    count = signing.sign_macos_app(app, config, log=messages.append)

    assert count == 3
    assert len(calls) == 5
    assert calls[0][0] == ["xattr", "-cr", str(app)]
    sign_commands = [command for command, _ in calls[1:4]]
    assert [command[-1] for command in sign_commands] == [
        str(deep),
        str(shallow),
        str(app),
    ]
    for command in sign_commands:
        assert command[:7] == [
            "codesign",
            "--force",
            "--sign",
            "Developer ID Application: Demo",
            "--options",
            "runtime",
            "--entitlements",
        ]
        assert command[7] == str(entitlements)
    assert calls[4][0] == [
        "codesign",
        "--verify",
        "--deep",
        "--strict",
        "--verbose=2",
        str(app),
    ]
    assert not any(command[-1] == str(main) for command in sign_commands)
    assert any("signing 3 target(s)" in message for message in messages)
    assert all(kwargs["capture_output"] is True for _, kwargs in calls)

    calls.clear()
    simple = signing.SigningConfig(enabled=True, identity="-")
    assert signing.sign_macos_app(app, simple) == 3
    for command, _ in calls[1:4]:
        assert "--options" not in command
        assert "--entitlements" not in command

    calls.clear()
    assert signing.sign_macos_app(app, signing.SigningConfig()) == 0
    assert calls == []


def test_sign_macos_app_reports_codesign_failure(
    tmp_path: Path, monkeypatch
) -> None:
    app, *_ = _write_fake_app(tmp_path)

    def fake_run(command, **kwargs):
        if command[0] == "codesign" and "--force" in command:
            return subprocess.CompletedProcess(
                command, 1, "", "code object is not signed at all"
            )
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(signing.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="code object is not signed at all"):
        signing.sign_macos_app(
            app, signing.SigningConfig(enabled=True, identity="-")
        )


def test_sign_disk_image_skips_adhoc_and_signs_named(
    tmp_path: Path, monkeypatch
) -> None:
    dmg = tmp_path / "Demo.dmg"
    dmg.write_bytes(b"dmg")
    entitlements = tmp_path / "entitlements.plist"
    entitlements.write_text("<plist/>", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(signing.subprocess, "run", fake_run)
    assert signing.sign_disk_image(
        dmg, signing.SigningConfig(enabled=True, identity="-")
    ) is False
    assert signing.sign_disk_image(
        dmg,
        signing.SigningConfig(enabled=False, identity="Developer ID Application: Demo"),
    ) is False
    assert calls == []

    assert signing.sign_disk_image(
        dmg,
        signing.SigningConfig(
            enabled=True,
            identity="Developer ID Application: Demo",
            entitlements=entitlements,
        ),
    ) is True
    assert calls == [
        [
            "codesign",
            "--force",
            "--sign",
            "Developer ID Application: Demo",
            "--entitlements",
            str(entitlements),
            str(dmg),
        ]
    ]


@pytest.mark.parametrize("fmt", ["dmg", "zip"])
def test_fast_build_creates_outer_artifacts(
    tmp_path: Path, monkeypatch, fmt: str
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "2.0.0"\n',
        build_extra='artifact_name = "{name}-{version}-{format}"\n',
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder.sys, "platform", "darwin")
    calls = []

    def fake_create_dmg(app_dir, output_path, *, volume_name, staging_dir, log=None):
        calls.append(("dmg", app_dir, output_path, volume_name, staging_dir))
        assert app_dir.name == "demo-2.0.0-app.app"
        manifest = json.loads(
            (
                app_dir
                / "Contents"
                / "Resources"
                / "build-manifest.json"
            ).read_text(encoding="utf-8")
        )
        assert manifest["artifacts"][1] == {
            "format": "dmg",
            "path": "demo-2.0.0-dmg.dmg",
        }
        output_path.write_bytes(b"dmg-bytes")
        return output_path

    def fake_create_zip(app_dir, output_path, *, log=None):
        calls.append(("zip", app_dir, output_path))
        assert app_dir.name == "demo-2.0.0-app.app"
        assert (
            app_dir / "Contents" / "Resources" / "build-manifest.json"
        ).is_file()
        output_path.write_bytes(b"zip-bytes")
        return output_path

    sign_calls = []

    def fake_sign_disk_image(path, config, *, log=None):
        sign_calls.append((path, config))
        return False

    monkeypatch.setattr(builder, "create_dmg", fake_create_dmg)
    monkeypatch.setattr(builder, "create_zip", fake_create_zip)
    monkeypatch.setattr(builder, "sign_disk_image", fake_sign_disk_image)

    result = builder.build_fast(project, bundle_format=fmt, no_sign=True)

    app = (project_dir / "dist" / "demo-2.0.0-app.app").resolve()
    artifact = (project_dir / "dist" / f"demo-2.0.0-{fmt}.{fmt}").resolve()
    assert result == artifact
    assert artifact.read_bytes() == (
        b"dmg-bytes" if fmt == "dmg" else b"zip-bytes"
    )
    assert app.is_dir()
    assert list((project_dir / "dist").glob(".pywing-build-*")) == []
    assert len(calls) == 1 and calls[0][0] == fmt
    assert calls[0][1].parent.name.startswith(".pywing-build-")
    if fmt == "dmg":
        assert calls[0][3] == "Demo"
        assert calls[0][4] == calls[0][1].parent / ".dmg-src"
        assert len(sign_calls) == 1
        assert sign_calls[0][0] == calls[0][2]
    else:
        assert sign_calls == []
    manifest = json.loads(
        (app / "Contents" / "Resources" / "build-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["artifacts"] == [
        {"format": "app", "path": "demo-2.0.0-app.app"},
        {"format": fmt, "path": f"demo-2.0.0-{fmt}.{fmt}"},
    ]


def test_fast_build_outer_artifact_failure_preserves_existing_outputs(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder.sys, "platform", "darwin")

    dist = project_dir / "dist"
    old_app = dist / "demo.app"
    (old_app / "Contents").mkdir(parents=True)
    (old_app / "Contents" / "old.txt").write_text("old", encoding="utf-8")
    old_dmg = dist / "demo.dmg"
    old_dmg.write_bytes(b"old-dmg")

    def failing_create_dmg(app_dir, output_path, **kwargs):
        output_path.write_bytes(b"partial")
        raise RuntimeError("hdiutil failed")

    monkeypatch.setattr(builder, "create_dmg", failing_create_dmg)
    with pytest.raises(RuntimeError, match="hdiutil failed"):
        builder.build_fast(project, bundle_format="dmg", no_sign=True)

    assert (old_app / "Contents" / "old.txt").read_text() == "old"
    assert old_dmg.read_bytes() == b"old-dmg"
    assert list(dist.glob(".pywing-build-*")) == []


@pytest.mark.parametrize("fmt", ["app", "zip", "dmg"])
def test_fast_build_notarization_pipeline_order(
    tmp_path: Path, monkeypatch, fmt: str
) -> None:
    _clear_notarization_env(monkeypatch)
    monkeypatch.delenv("APPLE_SIGNING_IDENTITY", raising=False)
    monkeypatch.setenv(notarize.NOTARY_KEYCHAIN_PROFILE_ENV, "test-profile")
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "4.0.0"\n',
        build_extra=(
            "notarize = true\n"
            'signing_identity = "Developer ID Application: Demo"\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder.sys, "platform", "darwin")
    events = []

    def fake_sign(app_dir, config, *, log=None):
        events.append(("sign", app_dir.name))
        return 1

    def fake_notarize_app(app_dir, config, *, work_dir, log=None):
        events.append(("notarize_app", app_dir.name))
        assert config.keychain_profile == "test-profile"
        assert work_dir.name.startswith(".pywing-build-")
        assert (
            app_dir / "Contents" / "Resources" / "build-manifest.json"
        ).is_file()
        return "sub-app"

    def fake_notarize_file(path, config, *, log=None):
        events.append(("notarize_file", path.name))
        assert path.is_file()
        return "sub-dmg"

    def fake_staple(path, *, log=None):
        events.append(("staple", path.name))

    def fake_create_dmg(
        app_dir, output_path, *, volume_name, staging_dir, log=None
    ):
        events.append(("create_dmg", app_dir.name))
        output_path.write_bytes(b"dmg")
        return output_path

    def fake_sign_disk_image(path, config, *, log=None):
        events.append(("sign_dmg", path.name))
        return True

    def fake_create_zip(app_dir, output_path, *, log=None):
        events.append(("create_zip", app_dir.name))
        output_path.write_bytes(b"zip")
        return output_path

    monkeypatch.setattr(builder, "sign_macos_app", fake_sign)
    monkeypatch.setattr(builder, "notarize_macos_app", fake_notarize_app)
    monkeypatch.setattr(builder, "notarize_file", fake_notarize_file)
    monkeypatch.setattr(builder, "staple_artifact", fake_staple)
    monkeypatch.setattr(builder, "create_dmg", fake_create_dmg)
    monkeypatch.setattr(builder, "sign_disk_image", fake_sign_disk_image)
    monkeypatch.setattr(builder, "create_zip", fake_create_zip)

    result = builder.build_fast(project, bundle_format=fmt)

    app = (project_dir / "dist" / "demo.app").resolve()
    if fmt == "app":
        assert result == app
        assert events == [
            ("sign", "demo.app"),
            ("notarize_app", "demo.app"),
            ("staple", "demo.app"),
        ]
    elif fmt == "zip":
        artifact = (project_dir / "dist" / "demo.zip").resolve()
        assert result == artifact
        assert artifact.read_bytes() == b"zip"
        assert events == [
            ("sign", "demo.app"),
            ("notarize_app", "demo.app"),
            ("staple", "demo.app"),
            ("create_zip", "demo.app"),
        ]
    else:
        artifact = (project_dir / "dist" / "demo.dmg").resolve()
        assert result == artifact
        assert artifact.read_bytes() == b"dmg"
        assert events == [
            ("sign", "demo.app"),
            ("create_dmg", "demo.app"),
            ("sign_dmg", "demo.dmg"),
            ("notarize_file", "demo.dmg"),
            ("staple", "demo.dmg"),
        ]
    manifest = json.loads(
        (app / "Contents" / "Resources" / "build-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["notarization"] == {
        "enabled": True,
        "credentials": "keychain_profile",
        "target": "dmg" if fmt == "dmg" else "app",
    }
    assert manifest["signing"]["identity"] == "Developer ID Application: Demo"
    assert manifest["signing"]["ad_hoc"] is False
    assert list((project_dir / "dist").glob(".pywing-build-*")) == []


def test_macos_app_build_manifest_sign_and_hook_order(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("APPLE_SIGNING_IDENTITY", raising=False)
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "3.0.0"\n',
    )
    hook_script = project_dir / "hooks" / "phase.py"
    hook_script.parent.mkdir()
    hook_script.write_text(
        "import os, sys\n"
        "from pathlib import Path\n"
        "phase = sys.argv[1]\n"
        "with Path('phases.log').open('a', encoding='utf-8') as handle:\n"
        "    handle.write(phase + '\\n')\n"
        "if phase == 'after_pack':\n"
        "    bundle = Path(os.environ['PYWING_BUNDLE_DIR'])\n"
        "    (bundle / 'pack-marker.txt').write_text('packed')\n",
        encoding="utf-8",
    )
    toml_path = project_dir / "pywing.toml"
    project_dir.joinpath("phases.log").write_text("", encoding="utf-8")
    pack_cmd = _shell_command(sys.executable, str(hook_script), "after_pack")
    sign_cmd = _shell_command(sys.executable, str(hook_script), "after_sign")
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + f"after_pack = {json.dumps(pack_cmd)}\n"
        + f"after_sign = {json.dumps(sign_cmd)}\n",
        encoding="utf-8",
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(builder.sys, "platform", "darwin")
    seen: dict[str, object] = {}

    def fake_sign(app_dir: Path, config, *, log=None):
        manifest_path = (
            app_dir / "Contents" / "Resources" / "build-manifest.json"
        )
        seen["manifest_before_sign"] = manifest_path.is_file()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        seen["signing"] = manifest["signing"]
        seen["pack_marker_in_manifest"] = any(
            entry["path"] == "pack-marker.txt" for entry in manifest["files"]
        )
        with (project_dir / "phases.log").open("a", encoding="utf-8") as handle:
            handle.write("sign\n")
        return 1

    monkeypatch.setattr(builder, "sign_macos_app", fake_sign)

    bundle = builder.build_fast(project, app_bundle=True)

    assert (project_dir / "phases.log").read_text().splitlines() == [
        "after_pack",
        "sign",
        "after_sign",
    ]
    assert seen["manifest_before_sign"] is True
    assert seen["pack_marker_in_manifest"] is True
    assert seen["signing"] == {
        "enabled": True,
        "identity": "-",
        "ad_hoc": True,
        "hardened_runtime": False,
        "entitlements": None,
    }
    assert (bundle / "pack-marker.txt").read_text() == "packed"
    manifest = json.loads(
        (bundle / "Contents" / "Resources" / "build-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["signing"] == seen["signing"]


@windows_only
def test_windows_version_info_and_resource_script(tmp_path: Path) -> None:
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "1.2.3-beta"\n',
        build_extra='icon = "assets/App.ico"\npublisher = "Acme 公司"\n',
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            'title = "Demo"', 'title = "演示 \\"App\\""'
        ),
        encoding="utf-8",
    )
    icon = project_dir / "assets" / "App.ico"
    icon.parent.mkdir()
    icon.write_bytes(b"ico")
    project = load_project(project_dir)
    options = project.fast_options

    assert winapp.validate_windows_icon(options) == icon.resolve()
    info = winapp.windows_version_info(
        project, options, launcher_name="demo.exe"
    )
    assert info.product_name == '演示 "App"'
    assert info.file_description == '演示 "App"'
    assert info.company_name == "Acme 公司"
    assert info.internal_name == "demo"
    assert info.original_filename == "demo.exe"
    assert info.file_version == (1, 2, 3, 0)
    assert info.version_string == "1.2.3"

    script = winapp.render_resource_script(info, icon)
    assert "1 ICON" in script
    assert "App.ico" in script
    assert "FILEVERSION 1,2,3,0" in script
    assert "PRODUCTVERSION 1,2,3,0" in script
    assert 'VALUE "ProductName", "演示 ""App"""' in script
    assert 'VALUE "CompanyName", "Acme 公司"' in script
    assert 'VALUE "OriginalFilename", "demo.exe"' in script


@windows_only
def test_windows_icon_rejects_non_ico(tmp_path: Path) -> None:
    project_dir = _demo_project(tmp_path, build_extra='icon = "icon.png"\n')
    icon = project_dir / "icon.png"
    icon.write_bytes(b"png")
    project = load_project(project_dir)
    with pytest.raises(RuntimeError, match=r"\.ico"):
        winapp.validate_windows_icon(project.fast_options)


@windows_only
def test_resolve_publisher_prefers_config_then_authors_then_title(
    tmp_path: Path,
) -> None:
    configured_dir = _demo_project(
        tmp_path / "configured",
        pyproject='[project]\nname = "demo"\nauthors = [{name = "Alice"}]\n',
        build_extra='publisher = "Configured Co"\n',
    )
    configured = load_project(configured_dir)
    assert (
        winapp.resolve_publisher(configured, configured.fast_options)
        == "Configured Co"
    )

    author_dir = _demo_project(
        tmp_path / "author",
        pyproject='[project]\nname = "demo"\nauthors = [{name = "Alice"}]\n',
    )
    author = load_project(author_dir)
    assert winapp.resolve_publisher(author, author.fast_options) == "Alice"

    fallback_dir = _demo_project(tmp_path / "fallback")
    fallback = load_project(fallback_dir)
    assert winapp.resolve_publisher(fallback, fallback.fast_options) == "Demo"


def test_packaged_launcher_path_prefers_arch_specific(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "platforms"
    if sys.platform == "win32":
        path = root / "win" / "bin" / "pywing-launcher.exe"
    elif sys.platform == "darwin":
        path = root / "mac" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    else:
        path = root / "linux" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"prebuilt")
    monkeypatch.setattr(launcher, "_platforms_root", lambda: root)
    assert launcher.packaged_launcher_path() == path


def test_build_launcher_uses_packaged_prebuilt(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "platforms"
    if sys.platform == "win32":
        prebuilt = root / "win" / "bin" / "pywing-launcher.exe"
    elif sys.platform == "darwin":
        prebuilt = root / "mac" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    else:
        prebuilt = root / "linux" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    prebuilt.parent.mkdir(parents=True)
    prebuilt.write_bytes(b"packaged-launcher")
    monkeypatch.setattr(launcher, "_platforms_root", lambda: root)
    monkeypatch.delenv("PYWING_LAUNCHER_BIN", raising=False)
    monkeypatch.delenv("PYWING_FORCE_COMPILE_LAUNCHER", raising=False)
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("should not compile when prebuilt exists"),
    )
    result = launcher.build_launcher()
    assert result == prebuilt
    assert result.read_bytes() == b"packaged-launcher"


def test_build_launcher_override_beats_prebuilt(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "platforms"
    if sys.platform == "win32":
        prebuilt = root / "win" / "bin" / "pywing-launcher.exe"
    elif sys.platform == "darwin":
        prebuilt = root / "mac" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    else:
        prebuilt = root / "linux" / "bin" / f"pywing-launcher-{launcher.launcher_arch()}"
    prebuilt.parent.mkdir(parents=True)
    prebuilt.write_bytes(b"packaged")
    override = tmp_path / "override-launcher"
    override.write_bytes(b"override")
    monkeypatch.setattr(launcher, "_platforms_root", lambda: root)
    monkeypatch.setenv("PYWING_LAUNCHER_BIN", str(override))
    assert launcher.build_launcher().read_bytes() == b"override"


@windows_only
def test_build_windows_launcher_uses_prebuilt_without_compile(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    root = tmp_path / "platforms"
    prebuilt = root / "win" / "bin" / "pywing-launcher.exe"
    prebuilt.parent.mkdir(parents=True)
    prebuilt.write_bytes(b"PE-PREBUILT")
    monkeypatch.setattr(launcher, "_platforms_root", lambda: root)
    monkeypatch.delenv("PYWING_LAUNCHER_BIN", raising=False)
    monkeypatch.delenv("PYWING_FORCE_COMPILE_LAUNCHER", raising=False)
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("should not compile when prebuilt exists"),
    )
    target = tmp_path / "out" / "demo.exe"
    launcher.build_windows_launcher(target, project, project.fast_options)
    assert target.read_bytes() == b"PE-PREBUILT"


@windows_only
def test_build_windows_launcher_compiles_and_reuses_cache(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "0.5.0"\n',
        build_extra='publisher = "Acme"\nicon = "assets/App.ico"\n',
    )
    icon = project_dir / "assets" / "App.ico"
    icon.parent.mkdir()
    icon.write_bytes(b"icon-bytes")
    project = load_project(project_dir)
    monkeypatch.setenv("PYWING_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("PYWING_LAUNCHER_BIN", raising=False)
    monkeypatch.delenv("PYWING_FORCE_COMPILE_LAUNCHER", raising=False)
    # Icon requests branding: compile even if a packaged prebuilt exists.
    root = tmp_path / "platforms"
    prebuilt = root / "win" / "bin" / "pywing-launcher.exe"
    prebuilt.parent.mkdir(parents=True)
    prebuilt.write_bytes(b"PE-PREBUILT")
    monkeypatch.setattr(launcher, "_platforms_root", lambda: root)
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))
        rc_path = Path(command[4])
        rc_text = rc_path.read_text(encoding="utf-8-sig")
        assert "VERSIONINFO" in rc_text
        assert "Acme" in rc_text
        assert '1 ICON' in rc_text
        output = Path(command[3])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"PE-EXE")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    target = tmp_path / "out" / "demo.exe"
    result = launcher.build_windows_launcher(
        target, project, project.fast_options
    )
    assert result == target
    assert target.read_bytes() == b"PE-EXE"
    assert len(calls) == 1
    assert Path(calls[0][3]).is_file()
    assert not Path(calls[0][5]).exists()

    second = tmp_path / "out2" / "demo.exe"
    launcher.build_windows_launcher(second, project, project.fast_options)
    assert second.read_bytes() == b"PE-EXE"
    assert len(calls) == 1


@windows_only
def test_compile_windows_launcher_embeds_default_icon(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    default_icon = winapp.default_windows_icon()
    assert default_icon.is_file()
    monkeypatch.setenv("PYWING_CACHE_DIR", str(tmp_path / "cache"))
    captured: list[str] = []

    def fake_run(command, **kwargs):
        rc_path = Path(command[4])
        captured.append(rc_path.read_text(encoding="utf-8-sig"))
        output = Path(command[3])
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"PE-DEFAULT-ICON")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    target = tmp_path / "out" / "demo.exe"
    target.parent.mkdir(parents=True, exist_ok=True)
    launcher._compile_windows_launcher(target, project, project.fast_options)
    assert target.read_bytes() == b"PE-DEFAULT-ICON"
    assert len(captured) == 1
    assert str(default_icon.resolve()).replace("\\", "\\\\") in captured[0]
    assert "1 ICON" in captured[0]


@windows_only
def test_build_windows_launcher_reports_compiler_failure(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    monkeypatch.setenv("PYWING_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("PYWING_LAUNCHER_BIN", raising=False)
    monkeypatch.delenv("PYWING_FORCE_COMPILE_LAUNCHER", raising=False)
    # No packaged prebuilt → must compile; failure should surface.
    monkeypatch.setattr(launcher, "_platforms_root", lambda: tmp_path / "missing")
    calls: list[list[str]] = []

    def failing_run(command, **kwargs):
        calls.append(list(command))
        return subprocess.CompletedProcess(command, 1, "", "rc failed")

    monkeypatch.setattr(launcher.subprocess, "run", failing_run)
    with pytest.raises(RuntimeError, match="failed to build Windows launcher"):
        launcher.build_windows_launcher(
            tmp_path / "demo.exe", project, project.fast_options
        )
    assert not Path(calls[0][3]).exists()


@windows_only
def test_build_windows_launcher_honors_override_binary(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    override = tmp_path / "custom-launcher.exe"
    override.write_bytes(b"custom")
    monkeypatch.setenv("PYWING_LAUNCHER_BIN", str(override))
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("should not compile"),
    )
    target = tmp_path / "out" / "demo.exe"
    launcher.build_windows_launcher(target, project, project.fast_options)
    assert target.read_bytes() == b"custom"


@windows_only
def test_resolve_iscc_from_env_path_and_common_location(
    tmp_path: Path,
) -> None:
    fake = tmp_path / "ISCC.exe"
    fake.write_bytes(b"")
    assert wininstaller.resolve_iscc({"ISCC": str(fake), "PATH": ""}) == (
        fake.resolve()
    )
    assert wininstaller.resolve_iscc(
        {"INNO_SETUP_ISCC": str(fake), "PATH": ""}
    ) == fake.resolve()

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    on_path = bin_dir / "ISCC.exe"
    on_path.write_bytes(b"")
    on_path.chmod(0o755)
    assert wininstaller.resolve_iscc({"PATH": str(bin_dir)}) == (
        on_path.resolve()
    )

    local = tmp_path / "local"
    common = local / "Programs" / "Inno Setup 6" / "ISCC.exe"
    common.parent.mkdir(parents=True)
    common.write_bytes(b"")
    assert wininstaller.resolve_iscc(
        {"LOCALAPPDATA": str(local), "PATH": ""}
    ) == common.resolve()

    with pytest.raises(RuntimeError, match="Inno Setup"):
        wininstaller.resolve_iscc({"PATH": ""})


@windows_only
def test_render_inno_script_contains_expected_entries(tmp_path: Path) -> None:
    project_dir = _demo_project(
        tmp_path,
        pyproject=(
            '[project]\nname = "demo"\nversion = "1.2.3"\n'
            'authors = [{name = "Alice"}]\n'
        ),
        build_extra='publisher = "Acme"\n',
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            'title = "Demo"', "title = 'Demo \"App\" {x}'"
        ),
        encoding="utf-8",
    )
    icon = project_dir / "app.ico"
    icon.write_bytes(b"ico")
    project = load_project(project_dir)
    bundle_dir = project_dir / "dist" / "demo-fast"
    output_dir = project_dir / "dist"

    script = wininstaller.render_inno_script(
        project=project,
        options=project.fast_options,
        launcher_name="demo.exe",
        icon=icon,
        publisher="Acme",
        bundle_dir=bundle_dir,
        output_dir=output_dir,
        output_base="demo-setup",
    )

    assert 'AppId={{' in script
    assert 'AppName="Demo ""App"" {{x}"' in script
    assert 'DefaultDirName="{autopf}\\Demo ""App"" {{x}"' in script
    assert 'AppPublisher="Acme"' in script
    assert 'AppVersion="1.2.3"' in script
    assert "VersionInfoVersion=1.2.3.0" in script
    assert 'OutputBaseFilename="demo-setup"' in script
    assert f'SetupIconFile="{icon.resolve()}"' in script
    assert 'UninstallDisplayIcon="{app}\\demo.exe"' in script
    assert "recursesubdirs createallsubdirs" in script
    assert f'{bundle_dir.resolve()}{os.sep}*' in script
    assert 'Filename: "{app}\\demo.exe"' in script
    assert 'Tasks: desktopicon' in script
    assert "Flags: nowait postinstall skipifsilent" in script


@windows_only
def test_create_inno_installer_invokes_iscc_and_cleans_script(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(
        tmp_path,
        pyproject='[project]\nname = "demo"\nversion = "1.0.0"\n',
    )
    project = load_project(project_dir)
    bundle_dir = tmp_path / "staging" / "demo-fast"
    bundle_dir.mkdir(parents=True)
    (bundle_dir / "demo.exe").write_bytes(b"launcher")
    output_path = tmp_path / "staging" / "demo-setup.exe"
    fake_iscc = tmp_path / "ISCC.exe"
    fake_iscc.write_bytes(b"")
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(list(command))
        script_path = Path(command[-1])
        script_text = script_path.read_text(encoding="utf-8-sig")
        assert "AppName=" in script_text
        assert script_path.name.startswith(".pywing-installer-")
        output_path.write_bytes(b"installer")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(wininstaller, "resolve_iscc", lambda: fake_iscc)
    monkeypatch.setattr(wininstaller.subprocess, "run", fake_run)

    result = wininstaller.create_inno_installer(
        bundle_dir,
        output_path,
        project=project,
        options=project.fast_options,
        launcher_name="demo.exe",
        icon=None,
        publisher="Demo",
    )

    assert result == output_path
    assert output_path.read_bytes() == b"installer"
    assert len(calls) == 1
    assert calls[0][0] == str(fake_iscc)
    assert calls[0][1] == "/Qp"
    assert not list(output_path.parent.glob(".pywing-installer-*.iss"))


@windows_only
def test_create_inno_installer_reports_failure_and_removes_partial_output(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    output_path = tmp_path / "out" / "demo-setup.exe"
    fake_iscc = tmp_path / "ISCC.exe"
    fake_iscc.write_bytes(b"")

    def failing_run(command, **kwargs):
        output_path.write_bytes(b"partial")
        return subprocess.CompletedProcess(command, 1, "", "syntax error")

    monkeypatch.setattr(wininstaller, "resolve_iscc", lambda: fake_iscc)
    monkeypatch.setattr(wininstaller.subprocess, "run", failing_run)

    with pytest.raises(RuntimeError, match="ISCC exit code 1"):
        wininstaller.create_inno_installer(
            bundle_dir,
            output_path,
            project=project,
            options=project.fast_options,
            launcher_name="demo.exe",
            icon=None,
            publisher="Demo",
        )
    assert not output_path.exists()


@windows_only
def test_create_inno_installer_requires_produced_file(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    project = load_project(project_dir)
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    output_path = tmp_path / "out" / "demo-setup.exe"
    fake_iscc = tmp_path / "ISCC.exe"
    fake_iscc.write_bytes(b"")
    monkeypatch.setattr(wininstaller, "resolve_iscc", lambda: fake_iscc)
    monkeypatch.setattr(
        wininstaller.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, "", ""),
    )

    with pytest.raises(RuntimeError, match="did not produce expected installer"):
        wininstaller.create_inno_installer(
            bundle_dir,
            output_path,
            project=project,
            options=project.fast_options,
            launcher_name="demo.exe",
            icon=None,
            publisher="Demo",
        )


def test_packager_create_portable_zip_roundtrip(tmp_path: Path) -> None:
    source = tmp_path / "demo-fast"
    (source / "app" / "site-packages").mkdir(parents=True)
    (source / "empty").mkdir()
    (source / "demo.exe").write_bytes(b"MZ-launcher")
    (source / "app" / "site-packages" / "dep.py").write_text(
        "VALUE = 1\n", encoding="utf-8"
    )
    output = tmp_path / "out" / "demo.zip"

    result = packager.create_portable_zip(source, output)

    assert result == output
    with zipfile.ZipFile(output) as archive:
        names = set(archive.namelist())
        file_info = archive.getinfo("demo-fast/app/site-packages/dep.py")
        assert file_info.compress_type == zipfile.ZIP_DEFLATED
        assert archive.read("demo-fast/demo.exe") == b"MZ-launcher"
    assert "demo-fast/" in names
    assert "demo-fast/demo.exe" in names
    assert "demo-fast/app/site-packages/dep.py" in names
    assert "demo-fast/empty/" in names

    extract_dir = tmp_path / "extract"
    with zipfile.ZipFile(output) as archive:
        archive.extractall(extract_dir)
    assert (extract_dir / "demo-fast" / "demo.exe").read_bytes() == b"MZ-launcher"
    assert (extract_dir / "demo-fast" / "empty").is_dir()


def _prepare_windows_build(
    tmp_path: Path,
    monkeypatch,
    *,
    build_extra: str = "",
    pyproject: str | None = None,
    icon: bool = False,
) -> tuple[Path, object]:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(
        site,
        "demodep",
        files={"demodep.py": "VALUE = 1\n"},
        top_level=["demodep"],
    )
    project_dir = _demo_project(
        tmp_path,
        build_extra=build_extra,
        pyproject=pyproject
        or (
            '[project]\nname = "demo"\nversion = "0.5.0"\n'
            'dependencies = ["demodep"]\n'
        ),
    )
    if icon:
        icon_path = project_dir / "assets" / "App.ico"
        icon_path.parent.mkdir()
        icon_path.write_bytes(b"ico")
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder.sys, "platform", "win32")
    monkeypatch.setattr(
        builder,
        "build_launcher",
        lambda **kwargs: pytest.fail("Windows build should use pywing_host.exe"),
    )
    fake_host = tmp_path / "pywing_host.exe"
    fake_host.write_bytes(b"host-exe")
    monkeypatch.setattr(builder, "ensure_host_exe", lambda: fake_host)
    monkeypatch.setattr(
        builder,
        "build_windows_launcher",
        lambda *args, **kwargs: pytest.fail(
            "Windows build must not use pywing-launcher.exe"
        ),
    )
    return project_dir, project


@windows_only
def test_fast_build_windows_zip_bundle(tmp_path: Path, monkeypatch) -> None:
    project_dir, project = _prepare_windows_build(tmp_path, monkeypatch)
    result = builder.build_fast(project, bundle_format="zip")

    assert result == (project_dir / "dist" / "demo.zip").resolve()
    bundle = project_dir / "dist" / "demo-fast"
    assert bundle.is_dir()
    assert (bundle / "demo.exe").read_bytes() == b"host-exe"
    assert not (bundle / "pywing_host.exe").exists()
    with zipfile.ZipFile(result) as archive:
        names = set(archive.namelist())
    assert "demo-fast/" in names
    assert "demo-fast/demo.exe" in names
    assert "demo-fast/pywing_host.exe" not in names
    assert "demo-fast/build-manifest.json" in names
    assert "demo-fast/app/site-packages/demodep.pyc" in names
    assert "demo-fast/bootstrap.pyc" in names
    assert "demo-fast/bootstrap.py" not in names
    manifest = json.loads(
        (bundle / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["layout"] == "directory"
    assert manifest["signing"]["enabled"] is False
    assert manifest["artifacts"] == [
        {"format": "dir", "path": "demo-fast"},
        {"format": "zip", "path": "demo.zip"},
    ]
    assert "demo.exe" in {entry["path"] for entry in manifest["files"]}


@windows_only
def test_fast_build_windows_installer_bundle(tmp_path: Path, monkeypatch) -> None:
    project_dir, project = _prepare_windows_build(
        tmp_path,
        monkeypatch,
        pyproject=(
            '[project]\nname = "demo"\nversion = "1.2.0"\n'
            'authors = [{name = "Alice"}]\n'
            'dependencies = ["demodep"]\n'
        ),
        build_extra='icon = "assets/App.ico"\n',
        icon=True,
    )
    calls: list[dict] = []

    def fake_installer(bundle_dir, output_path, **kwargs):
        assert (bundle_dir / "demo.exe").is_file()
        calls.append(
            {
                "bundle_name": bundle_dir.name,
                "output_name": output_path.name,
                **kwargs,
            }
        )
        output_path.write_bytes(b"installer")
        return output_path

    monkeypatch.setattr(builder, "create_inno_installer", fake_installer)

    result = builder.build_fast(project, bundle_format="installer")

    assert result == (project_dir / "dist" / "demo-setup.exe").resolve()
    assert result.read_bytes() == b"installer"
    bundle = project_dir / "dist" / "demo-fast"
    assert (bundle / "demo.exe").is_file()
    assert len(calls) == 1
    assert calls[0]["bundle_name"] == "demo-fast"
    assert calls[0]["output_name"] == "demo-setup.exe"
    assert calls[0]["launcher_name"] == "demo.exe"
    assert calls[0]["icon"] == (project_dir / "assets" / "App.ico").resolve()
    assert calls[0]["publisher"] == "Alice"
    manifest = json.loads(
        (bundle / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["artifacts"] == [
        {"format": "dir", "path": "demo-fast"},
        {"format": "installer", "path": "demo-setup.exe"},
    ]


@windows_only
def test_fast_build_windows_installer_signed_update_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    from pywing.plugins.updater import PRIVATE_KEY_ENV
    from pywing.update_manifest import generate_keypair, sha256_file, verify_manifest

    priv, pub = generate_keypair()
    project_dir, _old_project = _prepare_windows_build(
        tmp_path,
        monkeypatch,
        pyproject=(
            '[project]\nname = "demo"\nversion = "1.4.0"\n'
            'authors = [{name = "Alice"}]\n'
            'dependencies = ["demodep"]\n'
        ),
    )
    toml_path = project_dir / "pywing.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8")
        + '\n[plugins.updater]\nurl = "https://example.com/releases/latest/download/"\n'
        + f'public_key = "{pub}"\n',
        encoding="utf-8",
    )
    project = load_project(project_dir)
    monkeypatch.setenv(PRIVATE_KEY_ENV, priv)

    def fake_installer(bundle_dir, output_path, **kwargs):
        output_path.write_bytes(b"installer-v1.4.0")
        return output_path

    monkeypatch.setattr(builder, "create_inno_installer", fake_installer)
    result = builder.build_fast(project, bundle_format="installer")

    feed_path = project_dir / "dist" / "update-windows-x64.json"
    assert feed_path.is_file()
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    verified = verify_manifest(
        feed,
        pub,
        expected_app_id="com.pywing.demo",
        expected_platform="windows",
        expected_arch="x64",
    )
    assert verified["version"] == "1.4.0"
    assert verified["kind"] == "inno-installer"
    assert verified["url"] == result.name
    assert verified["sha256"] == sha256_file(result)[0]

    bundle = project_dir / "dist" / "demo-fast"
    runtime_info = json.loads(
        (bundle / "app" / "updater-info.json").read_text(encoding="utf-8")
    )
    assert runtime_info == {
        "version": "1.4.0",
        "app_id": "com.pywing.demo",
        "channel": "stable",
        "platform": "windows",
        "arch": "x64",
        "launcher": "demo.exe",
        "app_name": project.title.strip() or project.name,
    }
    build_manifest = json.loads(
        (bundle / "build-manifest.json").read_text(encoding="utf-8")
    )
    assert "app/updater-info.json" in {
        entry["path"] for entry in build_manifest["files"]
    }
    bundled_py = bundle / "app" / "site-packages" / "pywing"
    assert (bundled_py / "update_manifest.py").is_file() or (
        bundled_py / "update_manifest.pyc"
    ).is_file()
    assert (bundled_py / "plugins" / "updater.py").is_file() or (
        bundled_py / "plugins" / "updater.pyc"
    ).is_file()

    # A signing failure (wrong private key) must leave previous outputs intact.
    other_priv, _other_pub = generate_keypair()
    monkeypatch.setenv(PRIVATE_KEY_ENV, other_priv)
    with pytest.raises(RuntimeError, match="does not match"):
        builder.build_fast(project, bundle_format="installer")
    assert result.read_bytes() == b"installer-v1.4.0"
    assert json.loads(feed_path.read_text(encoding="utf-8")) == verified

    # A later unsigned local build clears the stale manifest rather than leaving
    # an older signature next to a new unsigned installer.
    monkeypatch.delenv(PRIVATE_KEY_ENV, raising=False)
    builder.build_fast(project, bundle_format="installer")
    assert result.is_file() and not feed_path.exists()


@windows_only
def test_fast_build_windows_installer_failure_preserves_existing_outputs(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir, project = _prepare_windows_build(tmp_path, monkeypatch)
    dist = project_dir / "dist"
    old_bundle = dist / "demo-fast"
    old_bundle.mkdir(parents=True)
    (old_bundle / "old.txt").write_text("old", encoding="utf-8")
    old_installer = dist / "demo-setup.exe"
    old_installer.write_bytes(b"old-setup")

    def failing_installer(*args, **kwargs):
        raise RuntimeError("ISCC exploded")

    monkeypatch.setattr(builder, "create_inno_installer", failing_installer)

    with pytest.raises(RuntimeError, match="ISCC exploded"):
        builder.build_fast(project, bundle_format="installer")

    assert (old_bundle / "old.txt").read_text(encoding="utf-8") == "old"
    assert old_installer.read_bytes() == b"old-setup"
    assert not list(dist.glob(".pywing-build-*"))


@windows_only
def test_windows_build_rejects_non_ico_icon(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path, build_extra='icon = "icon.png"\n')
    (project_dir / "icon.png").write_bytes(b"png")
    project = load_project(project_dir)
    monkeypatch.setattr(builder.sys, "platform", "win32")
    with pytest.raises(RuntimeError, match=r"\.ico"):
        builder.build_fast(project, bundle_format="zip")


@pytest.mark.parametrize("fmt", ["zip", "installer"])
@windows_only
def test_cli_fast_passes_windows_bundle_formats(
    tmp_path: Path, monkeypatch, fmt: str
) -> None:
    project_dir = _demo_project(tmp_path)
    artifact = tmp_path / ("demo-setup.exe" if fmt == "installer" else "demo.zip")
    artifact.write_bytes(b"x" * 2048)
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return artifact

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "win32")
    result = CliRunner().invoke(
        main,
        ["build", "--path", str(project_dir), "--bundle", fmt],
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == fmt
    assert "Built" in result.output


@windows_only
def test_cli_fast_windows_uses_configured_installer_bundle(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(
        tmp_path, build_extra='bundle = "installer"\n'
    )
    artifact = tmp_path / "demo-setup.exe"
    artifact.write_bytes(b"x")
    calls: list[dict] = []

    def fake_build(project, **kwargs):
        calls.append(kwargs)
        return artifact

    monkeypatch.setattr(fastbuild, "build_fast", fake_build)
    monkeypatch.setattr("pywing.cli.sys.platform", "win32")
    result = CliRunner().invoke(
        main, ["build", "--path", str(project_dir)]
    )
    assert result.exit_code == 0, result.output
    assert calls and calls[0]["bundle_format"] == "installer"


def test_cli_fast_installer_rejected_off_windows(
    tmp_path: Path, monkeypatch
) -> None:
    project_dir = _demo_project(tmp_path)
    monkeypatch.setattr(fastbuild, "build_fast", lambda *a, **k: pytest.fail("no"))
    monkeypatch.setattr("pywing.cli.sys.platform", "darwin")
    result = CliRunner().invoke(
        main,
        [
            "build",
            "--path",
            str(project_dir),
            "--skip-frontend",
            "--bundle",
            "installer",
        ],
    )
    assert result.exit_code != 0
    assert "--bundle installer is only supported on Windows" in result.output


def test_cli_fast_zip_rejected_on_linux(tmp_path: Path, monkeypatch) -> None:
    project_dir = _demo_project(tmp_path)
    monkeypatch.setattr(fastbuild, "build_fast", lambda *a, **k: pytest.fail("no"))
    monkeypatch.setattr("pywing.cli.sys.platform", "linux")
    result = CliRunner().invoke(
        main,
        [
            "build",
            "--path",
            str(project_dir),
            "--skip-frontend",
            "--bundle",
            "zip",
        ],
    )
    assert result.exit_code != 0
    assert "--bundle zip is only supported on macOS and Windows" in result.output

def test_compile_sourceless_tree_imports_and_preserves_traceback_lines(
    tmp_path: Path, monkeypatch
) -> None:
    root = tmp_path / "src"
    package = root / "sourceless_pkg"
    (package / "__init__.py").parent.mkdir(parents=True)
    (package / "__init__.py").write_text("VALUE = 7\n", encoding="utf-8")
    (package / "mod.py").write_text(
        "def boom():\n    raise ValueError('boom')\n", encoding="utf-8"
    )

    stats = bytecode.compile_sourceless_tree(root, dfile_root=root)

    assert stats.compiled_files == 2
    assert not (package / "__init__.py").exists()
    assert not (package / "mod.py").exists()
    assert (package / "__init__.pyc").is_file()
    assert (package / "mod.pyc").is_file()
    assert not list(root.rglob("__pycache__"))

    monkeypatch.syspath_prepend(str(root))
    importlib.invalidate_caches()
    try:
        module = importlib.import_module("sourceless_pkg.mod")
        assert importlib.import_module("sourceless_pkg").VALUE == 7
        with pytest.raises(ValueError) as excinfo:
            module.boom()
        frames = traceback.extract_tb(excinfo.value.__traceback__)
        frame = frames[-1]
        assert frame.filename == "sourceless_pkg/mod.py"
        assert frame.lineno == 2
        assert frame.name == "boom"
    finally:
        for name in ("sourceless_pkg", "sourceless_pkg.mod"):
            sys.modules.pop(name, None)


def test_compile_sourceless_tree_reports_syntax_error(tmp_path: Path) -> None:
    root = tmp_path / "src"
    root.mkdir()
    broken = root / "broken.py"
    broken.write_text("def broken(:\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="failed to compile Python source"):
        bytecode.compile_sourceless_tree(root, dfile_root=root)

    assert broken.is_file()
    assert not (root / "broken.pyc").exists()


def test_bootstrap_runs_sourceless_entry_and_runtime_hook(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    app = bundle / "app"
    entry = app / "src-pywing" / "main.py"
    entry.parent.mkdir(parents=True)
    entry.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "import pthmod\n"
        "Path(os.environ['ENTRY_MARKER']).write_text(json.dumps({"
        "'name': __name__, 'file': __file__, 'argv': sys.argv, "
        "'pthmod': pthmod.VALUE}))\n",
        encoding="utf-8",
    )
    pthmod = app / "site-packages" / "pthmod.py"
    pthmod.parent.mkdir(parents=True)
    pthmod.write_text("VALUE = 42\n", encoding="utf-8")
    hook = app / "site-packages" / "_pywing" / "runtime_hooks" / "000_hook.py"
    hook.parent.mkdir(parents=True)
    hook.write_text(
        "import json, os\n"
        "from pathlib import Path\n"
        "Path(os.environ['HOOK_MARKER']).write_text(json.dumps({"
        "'frozen': getattr(__import__('sys'), 'pywing_frozen', False)}))\n",
        encoding="utf-8",
    )
    bytecode.compile_sourceless_file(entry, dfile="src-pywing/main.py")
    bytecode.compile_sourceless_file(pthmod, dfile="site-packages/pthmod.py")
    hook_pyc = bytecode.compile_sourceless_file(
        hook, dfile="site-packages/_pywing/runtime_hooks/000_hook.py"
    )
    bootstrap_source = bundle / "bootstrap.py"
    bootstrap_source.write_text(
        bootstrap.render_bootstrap(
            "src-pywing/main.py", ["_pywing/runtime_hooks/000_hook.pyc"]
        ),
        encoding="utf-8",
    )
    bootstrap_pyc = bytecode.compile_sourceless_file(
        bootstrap_source, dfile="bootstrap.py"
    )
    hook_marker = tmp_path / "hook.json"
    entry_marker = tmp_path / "entry.json"
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"}
    }
    env.update(
        {"HOOK_MARKER": str(hook_marker), "ENTRY_MARKER": str(entry_marker)}
    )
    result = subprocess.run(
        [sys.executable, "-B", "-s", str(bootstrap_pyc), "alpha", "--beta"],
        cwd=str(bundle),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(hook_marker.read_text())["frozen"] is True
    data = json.loads(entry_marker.read_text())
    assert data["name"] == "__main__"
    assert Path(data["file"]).resolve() == entry.with_suffix(".pyc").resolve()
    assert data["argv"] == [str(entry.with_suffix(".pyc").resolve()), "alpha", "--beta"]
    assert data["pthmod"] == 42
    assert hook_pyc.is_file()


def test_fast_build_bytecode_only_false_keeps_sources(
    tmp_path: Path, monkeypatch
) -> None:
    site = tmp_path / "site"
    _write_dist(site, "pywing", files={"pywing/__init__.py": ""})
    _write_dist(
        site,
        "demodep",
        files={"demodep.py": "VALUE = 1\n"},
        top_level=["demodep"],
    )
    project_dir = _demo_project(
        tmp_path,
        build_extra="bytecode_only = false\n",
        pyproject=(
            '[project]\nname = "demo"\nversion = "0.5.0"\n'
            'dependencies = ["demodep"]\n'
        ),
    )
    project = load_project(project_dir)
    plan = deps.resolve_dependencies(
        project, distributions=_site_distributions(site)
    )
    runtime_dir = _fake_runtime(tmp_path)
    launcher = _fake_launcher(tmp_path)
    monkeypatch.setattr(
        builder, "resolve_dependencies", lambda *args, **kwargs: plan
    )
    monkeypatch.setattr(builder, "ensure_runtime", lambda **kwargs: runtime_dir)
    monkeypatch.setattr(builder, "build_launcher", lambda **kwargs: launcher)
    monkeypatch.setattr(
        builder, "build_windows_launcher", _fake_windows_launcher
    )
    fake_host = tmp_path / "pywing_host.exe"
    fake_host.write_bytes(b"host-exe")
    monkeypatch.setattr(builder, "ensure_host_exe", lambda: fake_host)

    bundle = builder.build_fast(project, no_sign=True)

    assert (bundle / "bootstrap.py").is_file()
    assert not (bundle / "bootstrap.pyc").exists()
    assert (bundle / "app" / "src-pywing" / "main.py").is_file()
    assert (bundle / "app" / "site-packages" / "demodep.py").is_file()
    assert any(
        (bundle / "app" / "site-packages" / "__pycache__").glob("demodep*.pyc")
    )
    assert any((bundle / "app" / "src-pywing" / "__pycache__").iterdir())
    manifest = json.loads(
        (bundle / "build-manifest.json").read_text(encoding="utf-8")
    )
    paths = {entry["path"] for entry in manifest["files"]}
    assert "app/site-packages/demodep.py" in paths
    assert "bootstrap.py" in paths


def test_fast_build_bytecode_and_pywin32_options(tmp_path: Path) -> None:
    default_project = load_project(_demo_project(tmp_path / "default"))
    assert default_project.fast_options.bytecode_only is True
    assert default_project.fast_options.prune_pywin32 is True

    disabled_dir = _demo_project(
        tmp_path / "disabled",
        build_extra="bytecode_only = false\nprune_pywin32 = false\n",
    )
    disabled = load_project(disabled_dir)
    assert disabled.fast_options.bytecode_only is False
    assert disabled.fast_options.prune_pywin32 is False


@pytest.mark.parametrize(
    "extra",
    [
        'bytecode_only = "yes"\n',
        'prune_pywin32 = "yes"\n',
    ],
)
def test_project_rejects_non_bool_bytecode_prune_options(
    tmp_path: Path, extra: str
) -> None:
    project_dir = _demo_project(tmp_path, build_extra=extra)
    with pytest.raises(ValueError, match="must be a boolean"):
        load_project(project_dir)


def test_load_project_accepts_sourceless_entry(tmp_path: Path) -> None:
    project_dir = _demo_project(tmp_path)
    entry = project_dir / "src-pywing" / "main.py"
    bytecode.compile_sourceless_file(entry, dfile="src-pywing/main.py")
    project = load_project(project_dir)
    assert project.name == "demo"


def _write_pywin32_fixture(
    tmp_path: Path, *, app_main: str
) -> tuple[Path, Path, Path, list[str]]:
    site = tmp_path / "site"
    pywin32_files = {
        "pywin32.pth": "win32\nwin32\\lib\npythonwin\nimport pywin32_bootstrap\n",
        "pythoncom.py": "VALUE = 1\n",
        "win32/lib/pywintypes.py": "VALUE = 1\n",
        "win32/lib/pywin32_bootstrap.py": (
            "try:\n    import pywin32_system32\nexcept ImportError:\n    pass\n"
        ),
        "win32/lib/win32con.py": "WM_APP = 0x8000\n",
        "win32/lib/unused.py": "VALUE = 1\n",
        "win32/win32gui.pyd": b"pyd",
        "win32/license.txt": "license",
        "win32/test/test_api.py": "def test():\n    pass\n",
        "win32/Demos/demo.py": "print('demo')\n",
        "win32comext/shell/__init__.py": "",
        "win32comext/shell/shell.pyd": b"shell-pyd",
        "win32comext/shell/shellcon.py": "CSIDL_DESKTOP = 0\n",
        "win32comext/mapi/mapi.pyd": b"mapi-pyd",
        "win32comext/mapi/__init__.py": "",
        "win32com/__init__.py": "",
        "win32com/client/__init__.py": "from . import dynamic\n",
        "win32com/client/dynamic.py": "VALUE = 1\n",
        "win32com/test/test.py": "def test():\n    pass\n",
        "win32com/HTML/doc.html": "<html></html>",
        "pythonwin/__init__.py": "",
        "pythonwin/win32ui.pyd": b"ui-pyd",
        "adodbapi/adodbapi.py": "VALUE = 1\n",
        "PyWin32.chm": b"chm",
        "pywin32_system32/pywintypes312.dll": b"pywintypes-dll",
        "pywin32_system32/pythoncom312.dll": b"pythoncom-dll",
        "pywin32-312.dist-info/METADATA": "Name: pywin32\n",
    }
    for relative, content in pywin32_files.items():
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    host = site / "pywing" / "platforms" / "win" / "host.py"
    host.parent.mkdir(parents=True)
    host.write_text(
        "import pythoncom\nimport win32con\nimport win32gui\n",
        encoding="utf-8",
    )
    app_dir = tmp_path / "app"
    entry = app_dir / "src-pywing" / "main.py"
    entry.parent.mkdir(parents=True)
    entry.write_text(app_main, encoding="utf-8")
    return site, app_dir, entry, list(pywin32_files)


def test_prune_pywin32_keeps_reachable_modules_and_drops_unused(
    tmp_path: Path,
) -> None:
    site, app_dir, entry, owned = _write_pywin32_fixture(
        tmp_path, app_main="import win32gui\n"
    )

    result = prune.prune_pywin32(
        site,
        pywin32_files=owned,
        app_dir=app_dir,
        entry_path=entry,
    )

    assert result.pruned is True
    assert result.removed_files > 0
    for relative in (
        "pythoncom.py",
        "win32/win32gui.pyd",
        "win32/lib/win32con.py",
        "win32/lib/pywintypes.py",
        "win32/lib/pywin32_bootstrap.py",
        "pywin32_system32/pywintypes312.dll",
        "pywin32.pth",
        "pywin32-312.dist-info/METADATA",
        "win32/license.txt",
    ):
        assert (site / relative).is_file(), relative
    for relative in (
        "pythonwin",
        "win32comext",
        "win32com",
        "adodbapi",
        "PyWin32.chm",
        "win32/lib/unused.py",
        "win32/test",
        "win32/Demos",
    ):
        assert not (site / relative).exists(), relative


def test_prune_pywin32_keeps_reachable_win32com_and_win32comext(
    tmp_path: Path,
) -> None:
    site, app_dir, entry, owned = _write_pywin32_fixture(
        tmp_path,
        app_main=(
            "import win32gui\n"
            "import win32com.client\n"
            "from win32comext.shell import shell, shellcon\n"
        ),
    )

    result = prune.prune_pywin32(
        site,
        pywin32_files=owned,
        app_dir=app_dir,
        entry_path=entry,
    )

    assert result.pruned is True
    for relative in (
        "win32com/__init__.py",
        "win32com/client/__init__.py",
        "win32com/client/dynamic.py",
        "win32comext/shell/shell.pyd",
        "win32comext/shell/shellcon.py",
    ):
        assert (site / relative).is_file(), relative
    for relative in (
        "win32comext/mapi",
        "pythonwin",
        "win32com/test",
        "win32com/HTML",
        "PyWin32.chm",
    ):
        assert not (site / relative).exists(), relative


def test_prune_pywin32_skips_on_parse_error(tmp_path: Path) -> None:
    site, app_dir, entry, owned = _write_pywin32_fixture(
        tmp_path, app_main="import win32gui\n"
    )
    (app_dir / "src-pywing" / "broken.py").write_text(
        "def broken(:\n", encoding="utf-8"
    )

    result = prune.prune_pywin32(
        site,
        pywin32_files=owned,
        app_dir=app_dir,
        entry_path=entry,
    )

    assert result.pruned is False
    assert any("pywin32 pruning skipped" in warning for warning in result.warnings)
    assert (site / "pythonwin" / "win32ui.pyd").is_file()
    assert (site / "PyWin32.chm").is_file()


def test_winres_version_and_icon_builders(tmp_path: Path) -> None:
    import struct

    from pywing.fastbuild import winres
    from pywing.fastbuild.winapp import WindowsVersionInfo

    info = WindowsVersionInfo(
        product_name="Demo",
        file_description="Demo App",
        company_name="Acme",
        internal_name="demo",
        original_filename="demo.exe",
        file_version=(1, 2, 3, 4),
        version_string="1.2.3",
    )
    raw = winres.build_version_resource(info)
    length, value_len, kind = struct.unpack_from("<HHH", raw, 0)
    assert length == len(raw)
    assert value_len == 52
    assert kind == 0
    assert b"\x00V\x00S\x00_\x00V\x00E\x00R\x00S\x00I\x00O\x00N" in raw[:64]

    ico = tmp_path / "app.ico"
    payload = b"\x89PNG\r\n\x1a\nfake-png-bytes"
    ico_data = (
        struct.pack("<HHH", 0, 1, 1)
        + struct.pack("<BBBBHHII", 32, 32, 0, 0, 1, 32, len(payload), 22)
        + payload
    )
    ico.write_bytes(ico_data)
    group, images = winres.build_icon_resources(ico)
    assert struct.unpack_from("<HHH", group, 0) == (0, 1, 1)
    assert len(group) == 20
    assert struct.unpack_from("<BBBBHHIH", group, 6)[-1] == 1
    assert images == [(1, payload)]


def test_native_host_env_passes_python_home_and_site(tmp_path: Path) -> None:
    import sys
    import sysconfig

    from pywing.host.launcher import native_host_env

    project = load_project(_demo_project(tmp_path / "env-proj"))
    env = native_host_env(project)
    assert env["PYWING_HOST_PYTHON_HOME"] == str(Path(sys.base_prefix))
    purelib = sysconfig.get_paths().get("purelib")
    if purelib and Path(purelib).is_dir():
        assert purelib in env["PYWING_HOST_SITE_PACKAGES"].split(os.pathsep)


def test_macos_host_lookup_and_script_build(tmp_path: Path, monkeypatch) -> None:
    from pywing.host import launcher as host_launcher

    monkeypatch.setattr(host_launcher.sys, "platform", "darwin")
    repo = tmp_path / "repo"
    script = repo / "scripts" / "build_host.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    built = repo / "native" / "build" / "host" / "pywing_host"
    packaged = tmp_path / "pkg" / "platforms" / "mac" / "bin" / "pywing_host"
    monkeypatch.setattr(host_launcher, "_REPO_ROOT", repo)
    monkeypatch.setattr(host_launcher, "_packaged_host_exe", lambda: packaged)

    assert host_launcher.host_exe_path() == built
    with pytest.raises(RuntimeError, match="build_host.sh"):
        host_launcher.ensure_host_exe(build=False)

    packaged.parent.mkdir(parents=True)
    packaged.write_bytes(b"packaged-host")
    assert host_launcher.host_exe_path() == packaged
    assert host_launcher.ensure_host_exe() == packaged

    calls: list[tuple[list[str], str]] = []

    def fake_run(cmd, *, cwd, check=False):
        calls.append((cmd, cwd))
        built.parent.mkdir(parents=True, exist_ok=True)
        built.write_bytes(b"built-host")
        from subprocess import CompletedProcess

        return CompletedProcess(cmd, 0)

    packaged.unlink()
    monkeypatch.setattr(host_launcher.subprocess, "run", fake_run)
    exe = host_launcher.ensure_host_exe()
    assert exe == built
    assert exe.read_bytes() == b"built-host"
    assert calls == [(["bash", str(script)], str(repo))]


def test_slim_macos_native_host_bundle_keeps_loaded_dylib(tmp_path: Path) -> None:
    mac_bin = tmp_path / "pywing" / "platforms" / "mac" / "bin"
    mac_bin.mkdir(parents=True)
    for name in ("pywing_host", "pywing-launcher-arm64", "pywing_native.dylib"):
        (mac_bin / name).write_bytes(b"x")

    builder._slim_macos_native_host_bundle(tmp_path)

    assert sorted(p.name for p in mac_bin.iterdir()) == ["pywing_native.dylib"]
