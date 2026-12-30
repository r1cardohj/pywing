"""Orchestrate a fast directory bundle build."""

from __future__ import annotations

import compileall
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from pywing.host.launcher import ensure_host_exe
from pywing.plugins.config import plugin_import_targets
from pywing.project import FastBuildOptions, PywingProject

from .bootstrap import install_runtime_hooks, render_bootstrap
from .bytecode import compile_sourceless_file, compile_sourceless_tree
from .deps import copy_dependencies, resolve_dependencies
from .files import (
    copy_extra_resources,
    copy_project_tree,
    copy_pywing_runtime,
    project_ignore,
    replace_path,
)
from .launcher import (
    build_launcher,
    build_windows_launcher,  # noqa: F401 - re-exported for callers/tests
    launcher_filename,
)
from .macapp import ICON_FILENAME, install_icon, write_app_metadata
from .manifest import app_version, write_manifest
from .notarize import (
    notarization_manifest_entry,
    notarize_file,
    notarize_macos_app,
    resolve_notarization_config,
    staple_artifact,
)
from .packager import create_dmg, create_portable_zip, create_zip
from .prune import prune_pywin32
from .runtime import (
    LogFn,
    ensure_runtime,
    runtime_python_series,
    say,
)
from .signing import (
    resolve_signing_config,
    sign_disk_image,
    sign_macos_app,
    signing_manifest_entry,
)
from .stdlib import find_stdlib_layout, prune_runtime_stdlib
from .update_feed import write_update_feed, write_update_runtime_info
from .winapp import (
    resolve_publisher,
    validate_windows_icon,
    windows_version_info,
)
from .wininstaller import create_inno_installer

BUNDLE_FORMATS = frozenset({"dir", "app", "dmg", "zip", "installer"})
_BUNDLE_EXTENSIONS = {
    "app": ".app",
    "dmg": ".dmg",
    "zip": ".zip",
    "installer": ".exe",
}


def _check_runtime_python(runtime_dir: Path) -> None:
    detected = runtime_python_series(runtime_dir)
    local = (sys.version_info.major, sys.version_info.minor)
    if detected is not None and detected != local:
        raise RuntimeError(
            f"build interpreter Python {local[0]}.{local[1]} does not match "
            f"the bundled runtime Python {detected[0]}.{detected[1]}; run the "
            "build in an environment with the runtime's Python version"
        )


def _precompile(app_dir: Path, runtime_dir: Path, *, log: LogFn | None) -> None:
    _check_runtime_python(runtime_dir)
    started = time.perf_counter()
    ok = compileall.compile_dir(str(app_dir), quiet=2, force=True)
    if not ok:
        say(
            log,
            "[fast] warning: some Python files could not be precompiled; "
            "they will still be included as source",
        )
    say(log, f"[fast] precompiled bytecode in {time.perf_counter() - started:.2f}s")


def _pe_import_names(path: Path) -> set[str]:
    import struct

    try:
        data = path.read_bytes()
    except OSError:
        return set()
    if len(data) < 64 or data[:2] != b"MZ":
        return set()
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off : pe_off + 4] != b"PE\0\0":
        return set()
    opt_off = pe_off + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (112 if magic == 0x20B else 96)
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    sec_off = opt_off + struct.unpack_from("<H", data, pe_off + 20)[0]
    sections: list[tuple[int, int, int]] = []
    for i in range(num_sec):
        so = sec_off + i * 40
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", data, so + 8)
        sections.append((vaddr, max(vsize, rsize), rptr))

    def r2o(rva: int) -> int | None:
        for vaddr, span, rptr in sections:
            if vaddr <= rva < vaddr + span:
                return rptr + (rva - vaddr)
        return None

    names: set[str] = set()
    # Data directory 1 = import table, 13 = delay-import table (same layout).
    for entry_index in (1, 13):
        dir_pos = dd_off + entry_index * 8
        if dir_pos + 8 > len(data):
            continue
        imp_rva = struct.unpack_from("<I", data, dir_pos)[0]
        if not imp_rva:
            continue
        off = r2o(imp_rva)
        if off is None:
            continue
        for _ in range(512):
            if off + 20 > len(data):
                break
            _ilt, _ts, _fc, name_rva, _iat = struct.unpack_from(
                "<IIIII", data, off
            )
            if name_rva == 0:
                break
            no = r2o(name_rva)
            if no is None or no >= len(data):
                break
            end = data.find(b"\0", no)
            if end == -1:
                break
            names.add(data[no:end].decode("ascii", "ignore").lower())
            off += 20
    return names


def _prune_unreferenced_dlls(
    dlls_dir: Path, python_dll: Path | None
) -> None:
    if python_dll is None or not dlls_dir.is_dir() or not python_dll.is_file():
        return
    dll_map = {
        f.name.lower(): f
        for f in dlls_dir.iterdir()
        if f.is_file() and f.suffix.lower() == ".dll"
    }
    queue: list[Path] = [python_dll, *dlls_dir.glob("*.pyd")]
    referenced: set[str] = set()
    while queue:
        current = queue.pop()
        for dep in _pe_import_names(current):
            candidate = dll_map.get(dep)
            if candidate is not None and dep not in referenced:
                referenced.add(dep)
                queue.append(candidate)
    for name, path in dll_map.items():
        if name not in referenced:
            try:
                path.unlink()
            except OSError:
                pass


def _slim_native_host_bundle(site_packages: Path, runtime_bundle: Path) -> None:
    # .lib files are link-time import libraries; embedded CPython never links code.
    libs_dir = runtime_bundle / "libs"
    if libs_dir.is_dir():
        shutil.rmtree(libs_dir, ignore_errors=True)
    python_dll = next(
        (
            f
            for f in sorted(runtime_bundle.glob("python3*.dll"))
            if f.name[7:-4].rstrip("t").isdigit() and f.name[7:-4].rstrip("t")
        ),
        None,
    )
    _prune_unreferenced_dlls(runtime_bundle / "DLLs", python_dll)

    # Stdlib pruning removes .py files first; drop non-code data (venv scripts,
    # activation shells, etc.) left in directories that no longer hold modules.
    lib_dir = runtime_bundle / "Lib"
    if lib_dir.is_dir():
        for directory in sorted(
            (p for p in lib_dir.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        ):
            if directory.name in {"site-packages", "__pycache__", "lib-dynload"}:
                continue
            try:
                children = list(directory.iterdir())
            except OSError:
                continue
            if any(
                c.is_file() and c.suffix.lower() in {".py", ".pyc", ".pyd", ".dll"}
                for c in children
            ):
                continue
            for child in children:
                if child.is_file():
                    try:
                        child.unlink()
                    except OSError:
                        pass
        for directory in sorted(
            (p for p in lib_dir.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        ):
            if directory.name != "site-packages":
                try:
                    directory.rmdir()
                except OSError:
                    pass

    # The host exe statically embeds the native engine and exports pn_host_*/pn_ui_*,
    # so the Python fallback DLL, old launcher and duplicate loader are unused.
    bin_dir = site_packages / "pywing" / "platforms" / "win" / "bin"
    for name in ("pywing-launcher.exe", "pywing_native.dll", "WebView2Loader.dll"):
        target = bin_dir / name
        if target.is_file():
            target.unlink()


def _slim_macos_native_host_bundle(site_packages: Path) -> None:
    # The bundle entry is the C++ host itself; legacy launchers and a second
    # copy of pywing_host in site-packages are redundant. pywing_native.dylib
    # stays in platforms/mac/bin because load_host_library() loads it from there.
    bin_dir = site_packages / "pywing" / "platforms" / "mac" / "bin"
    if not bin_dir.is_dir():
        return
    for target in sorted(bin_dir.iterdir()):
        if (
            target.name == "pywing_host"
            or target.name.startswith("pywing-launcher")
        ) and (target.is_file() or target.is_symlink()):
            target.unlink()


def _compile_sourceless(
    app_dir: Path,
    runtime_dir: Path,
    bootstrap_path: Path,
    *,
    log: LogFn | None,
) -> None:
    _check_runtime_python(runtime_dir)
    started = time.perf_counter()
    compile_sourceless_tree(app_dir, dfile_root=app_dir, log=log)
    layout = find_stdlib_layout(runtime_dir)
    if layout is None:
        say(
            log,
            "[fast] warning: could not locate the bundled runtime standard "
            "library; leaving its Python sources in place",
        )
    else:
        compile_sourceless_tree(
            layout.root,
            skip_dirs=(layout.root / "site-packages",),
            dfile_root=runtime_dir,
            log=log,
        )
    compile_sourceless_file(bootstrap_path, dfile="bootstrap.py")
    say(
        log,
        f"[fast] bytecode-only bundle ready in {time.perf_counter() - started:.2f}s",
    )


def _platform_token() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform or "unknown"


def _arch_token() -> str:
    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    if machine in {"x86_64", "amd64", "x64"}:
        return "x64"
    if machine in {"x86", "i386", "i686"}:
        return "x86"
    return machine or "unknown"


def render_artifact_name(
    project: PywingProject,
    options: FastBuildOptions,
    *,
    app_bundle: bool = False,
    output_format: str | None = None,
) -> str:
    """Render the output bundle name from ``[build].artifact_name``."""
    if output_format is None:
        output_format = "app" if app_bundle else "dir"
    if output_format not in BUNDLE_FORMATS:
        raise RuntimeError(f"unsupported bundle format: {output_format!r}")
    if options.artifact_name is None:
        if output_format == "dir":
            return f"{project.name}-fast"
        if output_format == "app":
            return f"{project.name}.app"
        if output_format == "installer":
            return f"{project.name}-setup.exe"
        return f"{project.name}.{output_format}"
    tokens = {
        "name": project.name,
        "version": app_version(project) or "0.0.0",
        "platform": _platform_token(),
        "arch": _arch_token(),
        "format": output_format,
    }
    try:
        rendered = options.artifact_name.format(**tokens)
    except (KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(
            f"invalid [build].artifact_name template: {options.artifact_name!r}: {exc}"
        ) from exc
    extension = _BUNDLE_EXTENSIONS.get(output_format)
    if extension and not rendered.endswith(extension):
        rendered += extension
    if (
        not rendered
        or rendered in {".", ".."}
        or rendered.startswith(".")
        or any(char in rendered for char in "/\\:\x00")
        or Path(rendered).name != rendered
    ):
        raise RuntimeError(
            f"[build].artifact_name rendered an unsafe output name: {rendered!r}"
        )
    return rendered


def _safe_output_path(
    out_dir: Path, name: str, project_root: Path, label: str
) -> Path:
    path = (out_dir / name).resolve()
    if (
        path.parent != out_dir.resolve()
        or path == project_root.resolve()
        or path == out_dir.resolve()
    ):
        raise RuntimeError(f"refusing unsafe {label} output path: {path}")
    return path


def _path_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(
        child.stat().st_size for child in path.rglob("*") if child.is_file()
    )


def _run_build_hooks(
    project: PywingProject,
    commands: tuple[str, ...],
    phase: str,
    bundle_dir: Path,
    *,
    bundle_format: str,
    layout: str,
    log: LogFn | None,
) -> None:
    if not commands:
        return
    env = os.environ.copy()
    env.update(
        {
            "PYWING_APP_NAME": project.name,
            "PYWING_APP_VERSION": app_version(project) or "0.0.0",
            "PYWING_BUNDLE_DIR": str(bundle_dir),
            "PYWING_BUNDLE_FORMAT": bundle_format,
            "PYWING_BUNDLE_LAYOUT": layout,
        }
    )
    for command in commands:
        say(log, f"[fast] running {phase}: {command}")
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=project.root,
                env=env,
                check=False,
            )
        except OSError as exc:
            raise RuntimeError(
                f"{phase} hook could not start: {command}: {exc}"
            ) from exc
        if completed.returncode != 0:
            raise RuntimeError(
                f"{phase} hook failed with exit code {completed.returncode}: "
                f"{command}"
            )


def build_fast(
    project: PywingProject,
    *,
    console: bool = False,
    app_bundle: bool = False,
    bundle_format: str | None = None,
    no_sign: bool = False,
    log: LogFn | None = None,
) -> Path:
    """Build a directory bundle, macOS app/dmg/zip, or Windows zip/installer."""
    started = time.perf_counter()
    if bundle_format is not None:
        requested_format = bundle_format
    elif app_bundle:
        requested_format = "app"
    else:
        requested_format = project.fast_options.bundle
    if requested_format not in BUNDLE_FORMATS:
        raise RuntimeError(f"unsupported bundle format: {requested_format!r}")
    if requested_format in {"app", "dmg"} and sys.platform != "darwin":
        raise RuntimeError("macOS bundles are only supported on macOS")
    if requested_format == "zip" and sys.platform not in {"darwin", "win32"}:
        raise RuntimeError(
            "zip bundles are only supported on macOS and Windows"
        )
    if requested_format == "installer" and sys.platform != "win32":
        raise RuntimeError(
            "Windows installers are only supported on Windows"
        )
    app_bundle = requested_format in {"app", "dmg", "zip"} and sys.platform == "darwin"
    assets = project.frontend_dist
    if not project.is_native_ui and not (assets / "index.html").is_file():
        raise RuntimeError(
            f"frontend assets not found: {assets / 'index.html'}. "
            "Configure [build] frontend_dist in pywing.toml and build the "
            "frontend first."
        )

    try:
        entry_rel = project.entry.relative_to(project.root).as_posix()
    except ValueError as exc:
        raise RuntimeError(
            f"entry must live inside the project directory: {project.entry}"
        ) from exc

    options = project.fast_options
    signing_config = resolve_signing_config(
        options, app_bundle=app_bundle, no_sign=no_sign
    )
    notarization_config = resolve_notarization_config(
        options,
        signing_config,
        app_bundle=app_bundle,
        no_sign=no_sign,
    )
    notarization_target: str | None = None
    if notarization_config.enabled:
        notarization_target = "dmg" if requested_format == "dmg" else "app"
    windows_icon = validate_windows_icon(options) if sys.platform == "win32" else None
    plan = resolve_dependencies(project, options, log=log)

    runtime_dir = ensure_runtime(log=log)
    launcher: Path | None = None
    if sys.platform not in {"win32", "darwin"}:
        launcher = build_launcher(log=log)

    out_dir = project.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    layout = "macos_app" if app_bundle else "directory"
    hook_bundle_format = "app" if app_bundle else "dir"
    bundle_name = render_artifact_name(project, options, app_bundle=app_bundle)
    final_dir = _safe_output_path(out_dir, bundle_name, project.root, "bundle")
    artifact_name: str | None = None
    final_artifact: Path | None = None
    if requested_format in {"dmg", "zip", "installer"}:
        artifact_name = render_artifact_name(
            project,
            options,
            app_bundle=app_bundle,
            output_format=requested_format,
        )
        final_artifact = _safe_output_path(
            out_dir, artifact_name, project.root, "artifact"
        )
    artifacts = [
        {
            "format": "app" if app_bundle else "dir",
            "path": bundle_name,
        }
    ]
    if artifact_name is not None:
        artifacts.append({"format": requested_format, "path": artifact_name})

    staging_root = Path(tempfile.mkdtemp(prefix=".pywing-build-", dir=out_dir))
    staging = staging_root / bundle_name
    try:
        staging.mkdir()
        contents_dir: Path | None = None
        resources_dir: Path | None = None
        macos_dir: Path | None = None
        if app_bundle:
            contents_dir = staging / "Contents"
            resources_dir = contents_dir / "Resources"
            macos_dir = contents_dir / "MacOS"
            resources_dir.mkdir(parents=True)
            macos_dir.mkdir(parents=True)
            bundle_root = resources_dir
            resources_root = resources_dir
            resources_relpath = "Contents/Resources"
            bootstrap_resources_rel = "."
        else:
            bundle_root = staging
            resources_root = staging / "resources"
            resources_root.mkdir(parents=True, exist_ok=True)
            resources_relpath = "resources"
            bootstrap_resources_rel = "resources"

        shutil.copytree(runtime_dir, bundle_root / "runtime", symlinks=True)

        app_dir = bundle_root / "app"
        if options.files:
            copy_project_tree(project, app_dir, options.files)
        else:
            shutil.copytree(
                project.root,
                app_dir,
                ignore=project_ignore(
                    project.root, project.output_dir, project.frontend_dist
                ),
                symlinks=False,
            )
        site_packages = app_dir / "site-packages"
        site_packages.mkdir(parents=True, exist_ok=True)

        pywing_source = Path(__file__).resolve().parent.parent
        copy_pywing_runtime(pywing_source, site_packages / "pywing")
        copy_dependencies(plan, site_packages, log=log)
        installed_hooks = install_runtime_hooks(plan.runtime_hooks, site_packages)
        hook_source_paths = [site_packages / rel for rel in installed_hooks]
        bytecode_enabled = options.precompile and options.bytecode_only
        if bytecode_enabled:
            runtime_hooks = [
                Path(rel).with_suffix(".pyc").as_posix()
                if rel.endswith(".py")
                else rel
                for rel in installed_hooks
            ]
        else:
            runtime_hooks = installed_hooks

        conf_lines = ["entry=" + entry_rel, "app=app"]
        if console:
            conf_lines.append("console=1")
        (bundle_root / "launcher.conf").write_text(
            "\n".join(conf_lines) + "\n", encoding="utf-8"
        )
        (bundle_root / "bootstrap.py").write_text(
            render_bootstrap(
                entry_rel, runtime_hooks, resources_rel=bootstrap_resources_rel
            ),
            encoding="utf-8",
        )

        try:
            seed_modules = plugin_import_targets(project.plugins)
        except ValueError as exc:
            raise RuntimeError(f"invalid [plugins] config: {exc}") from exc

        if sys.platform == "win32" and options.prune_pywin32:
            pywin32_package = next(
                (item for item in plan.packages if item.name == "pywin32"),
                None,
            )
            if pywin32_package is not None:
                prune_result = prune_pywin32(
                    site_packages,
                    pywin32_files=getattr(pywin32_package.dist, "files", None)
                    or (),
                    app_dir=app_dir,
                    entry_path=app_dir / entry_rel,
                    bootstrap_path=bundle_root / "bootstrap.py",
                    runtime_hook_paths=hook_source_paths,
                    seed_modules=seed_modules,
                    hidden_imports=plan.hidden_imports,
                    enabled=options.prune_pywin32,
                    log=log,
                )
                for warning in prune_result.warnings:
                    if warning not in plan.warnings:
                        plan.warnings.append(warning)

        native_host_build = sys.platform in {"win32", "darwin"}
        seed_modules_for_prune = seed_modules
        stdlib_include = options.include_stdlib
        if native_host_build:
            seed_modules_for_prune = tuple(
                dict.fromkeys(
                    (
                        *seed_modules,
                        "asyncio",
                        "asyncio.subprocess",
                        "base64",
                        "concurrent.futures",
                        "ctypes",
                        "ctypes.wintypes",
                        "dataclasses",
                        "email",
                        "email.mime.text",
                        "email.mime.multipart",
                        "hashlib",
                        "hmac",
                        "http.client",
                        "http.server",
                        "inspect",
                        "json",
                        "logging",
                        "mimetypes",
                        "multiprocessing.connection",
                        "pathlib",
                        "queue",
                        "runpy",
                        "secrets",
                        "selectors",
                        "shutil",
                        "signal",
                        "site",
                        "socket",
                        "ssl",
                        "struct",
                        "subprocess",
                        "tempfile",
                        "threading",
                        "tomllib",
                        "traceback",
                        "typing",
                        "urllib.error",
                        "urllib.parse",
                        "urllib.request",
                        "uuid",
                        "webbrowser",
                        "pywing.host.app_runner",
                        "pywing.host.backend",
                        "pywing.host.context",
                        "pywing.host.menus",
                        "pywing.host.services",
                        "pywing.host.webview_backend",
                        "pywing.host.webview_runner",
                        "pywing.host.window_ops",
                        "pywing.plugins.automation",
                        "pywing.plugins.clipboard",
                        "pywing.plugins.dialogs",
                        "pywing.plugins.global_shortcut",
                        "pywing.plugins.notifications",
                        "pywing.plugins.single_instance",
                        "pywing.plugins.updater",
                    )
                )
            )
        if options.prune_stdlib:
            prune_runtime_stdlib(
                bundle_root / "runtime",
                app_dir=app_dir,
                entry_path=app_dir / entry_rel,
                bootstrap_path=bundle_root / "bootstrap.py",
                runtime_hook_paths=hook_source_paths,
                seed_modules=seed_modules_for_prune,
                include=stdlib_include,
                exclude=options.exclude_stdlib,
                enabled=options.prune_stdlib,
                log=log,
            )

        launcher_name = launcher_filename(project.name)
        if app_bundle:
            assert macos_dir is not None
            launcher_dest = macos_dir / launcher_name
        else:
            launcher_dest = staging / launcher_name
        if native_host_build:
            host_exe = ensure_host_exe()
            shutil.copy2(host_exe, launcher_dest)
            if sys.platform == "win32":
                from .winres import apply_windows_host_resources

                apply_windows_host_resources(
                    launcher_dest,
                    windows_version_info(
                        project, options, launcher_name=launcher_dest.name
                    ),
                    windows_icon,
                )
                _slim_native_host_bundle(site_packages, bundle_root / "runtime")
                loader_candidates = (
                    host_exe.parent / "WebView2Loader.dll",
                    Path(__file__).resolve().parent.parent
                    / "platforms"
                    / "win"
                    / "bin"
                    / "WebView2Loader.dll",
                )
                for loader_dll in loader_candidates:
                    if loader_dll.is_file():
                        shutil.copy2(loader_dll, staging / "WebView2Loader.dll")
                        break
            else:
                launcher_dest.chmod(
                    launcher_dest.stat().st_mode
                    | stat.S_IXUSR
                    | stat.S_IXGRP
                    | stat.S_IXOTH
                )
                _slim_macos_native_host_bundle(site_packages)
            say(log, f"[fast] C++ host entry: {launcher_dest.name}")
        else:
            assert launcher is not None
            shutil.copy2(launcher, launcher_dest)
            launcher_dest.chmod(
                launcher_dest.stat().st_mode
                | stat.S_IXUSR
                | stat.S_IXGRP
                | stat.S_IXOTH
            )

        write_update_runtime_info(
            project,
            app_dir,
            platform_token=_platform_token(),
            arch_token=_arch_token(),
        )

        if options.precompile:
            if bytecode_enabled:
                _compile_sourceless(
                    app_dir,
                    bundle_root / "runtime",
                    bundle_root / "bootstrap.py",
                    log=log,
                )
            else:
                _precompile(app_dir, runtime_dir, log=log)

        if app_bundle:
            assert contents_dir is not None and resources_dir is not None
            icon_file = install_icon(project, options, resources_dir)
            write_app_metadata(
                contents_dir,
                project,
                executable=launcher_name,
                icon_file=icon_file,
            )
            manifest_dir = resources_dir
            runtime_relpath = "Contents/Resources/runtime"
        else:
            manifest_dir = staging
            runtime_relpath = "runtime"

        reserved_names = (
            {
                "runtime",
                "app",
                "launcher.conf",
                "bootstrap.py",
                "bootstrap.pyc",
                "build-manifest.json",
                ICON_FILENAME,
            }
            if app_bundle
            else ()
        )
        extra_manifest = copy_extra_resources(
            options.extra_resources,
            resources_root,
            project_root=project.root,
            reserved_names=reserved_names,
        )

        _run_build_hooks(
            project,
            options.after_pack,
            "after_pack",
            staging,
            bundle_format=hook_bundle_format,
            layout=layout,
            log=log,
        )

        signing_info = signing_manifest_entry(
            signing_config, project_root=project.root
        )

        def _write_manifest() -> Path:
            return write_manifest(
                staging,
                project,
                plan,
                entry_rel=entry_rel,
                runtime_hooks=runtime_hooks,
                runtime_dir=runtime_dir,
                manifest_dir=manifest_dir,
                runtime_relpath=runtime_relpath,
                layout=layout,
                resources_relpath=resources_relpath,
                extra_resources=extra_manifest,
                signing=signing_info,
                notarization=notarization_manifest_entry(
                    notarization_config, target=notarization_target
                ),
                artifacts=artifacts,
            )

        if app_bundle:
            # The manifest lives inside the sealed bundle, so write it before
            # signing and notarization; after_sign runs after those steps for
            # app/zip and after app signing for DMG packaging.
            manifest_path = _write_manifest()
            say(
                log,
                f"[fast] manifest: {manifest_path.relative_to(staging).as_posix()}",
            )
            sign_macos_app(staging, signing_config, log=log)
            if notarization_target == "app":
                notarize_macos_app(
                    staging,
                    notarization_config,
                    work_dir=staging_root,
                    log=log,
                )
                staple_artifact(staging, log=log)
            _run_build_hooks(
                project,
                options.after_sign,
                "after_sign",
                staging,
                bundle_format=hook_bundle_format,
                layout=layout,
                log=log,
            )
        else:
            _run_build_hooks(
                project,
                options.after_sign,
                "after_sign",
                staging,
                bundle_format=hook_bundle_format,
                layout=layout,
                log=log,
            )
            manifest_path = _write_manifest()
            say(
                log,
                f"[fast] manifest: {manifest_path.relative_to(staging).as_posix()}",
            )

        staged_artifact: Path | None = None
        if final_artifact is not None:
            assert artifact_name is not None
            staged_artifact = staging_root / artifact_name
            if requested_format == "dmg":
                create_dmg(
                    staging,
                    staged_artifact,
                    volume_name=project.title.strip() or project.name,
                    staging_dir=staging_root / ".dmg-src",
                    log=log,
                )
                sign_disk_image(staged_artifact, signing_config, log=log)
                if notarization_config.enabled:
                    notarize_file(staged_artifact, notarization_config, log=log)
                    staple_artifact(staged_artifact, log=log)
            elif requested_format == "zip":
                if app_bundle:
                    create_zip(staging, staged_artifact, log=log)
                else:
                    create_portable_zip(staging, staged_artifact, log=log)
            elif requested_format == "installer":
                create_inno_installer(
                    staging,
                    staged_artifact,
                    project=project,
                    options=options,
                    launcher_name=launcher_name,
                    icon=windows_icon,
                    publisher=resolve_publisher(project, options),
                    log=log,
                )

        # Sign the staged artifact before replacing previous outputs so a
        # signing error (bad/mismatched key) leaves prior outputs intact.
        staged_update_feed = write_update_feed(
            project,
            staged_artifact if staged_artifact is not None else staging,
            bundle_format=requested_format,
            platform_token=_platform_token(),
            arch_token=_arch_token(),
            output_dir=staging_root,
            log=log,
        )

        if final_dir.exists():
            shutil.rmtree(final_dir)
        replace_path(staging, final_dir)
        result = final_dir
        if final_artifact is not None:
            assert staged_artifact is not None
            if final_artifact.exists():
                if final_artifact.is_dir():
                    shutil.rmtree(final_artifact)
                else:
                    final_artifact.unlink()
            replace_path(staged_artifact, final_artifact)
            result = final_artifact
        if staged_update_feed is not None:
            target_feed = out_dir / staged_update_feed.name
            target_feed.unlink(missing_ok=True)
            replace_path(staged_update_feed, target_feed)
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)

    size = _path_size(result)
    label = "bundle" if result == final_dir else "artifact"
    say(
        log,
        f"[fast] {label} ready: {result} ({size / (1024 * 1024):.1f} MB, "
        f"{time.perf_counter() - started:.1f}s)",
    )
    return result
