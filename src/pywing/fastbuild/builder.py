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

from pywing.project import FastBuildOptions, PywingProject

from .bootstrap import install_runtime_hooks, render_bootstrap
from .deps import copy_dependencies, resolve_dependencies
from .files import copy_extra_resources, copy_project_tree, project_ignore
from .launcher import build_launcher, launcher_filename
from .macapp import ICON_FILENAME, install_icon, write_app_metadata
from .manifest import app_version, write_manifest
from .runtime import (
    LogFn,
    ensure_runtime,
    runtime_python_series,
    say,
)
from .signing import (
    resolve_signing_config,
    sign_macos_app,
    signing_manifest_entry,
)


def _precompile(app_dir: Path, runtime_dir: Path, *, log: LogFn | None) -> None:
    detected = runtime_python_series(runtime_dir)
    local = (sys.version_info.major, sys.version_info.minor)
    if detected is not None and detected != local:
        raise RuntimeError(
            f"build interpreter Python {local[0]}.{local[1]} does not match "
            f"the bundled runtime Python {detected[0]}.{detected[1]}; run the "
            "build in an environment with the runtime's Python version"
        )
    started = time.perf_counter()
    ok = compileall.compile_dir(str(app_dir), quiet=2, force=True)
    if not ok:
        say(
            log,
            "[fast] warning: some Python files could not be precompiled; "
            "they will still be included as source",
        )
    say(log, f"[fast] precompiled bytecode in {time.perf_counter() - started:.2f}s")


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
    project: PywingProject, options: FastBuildOptions, *, app_bundle: bool
) -> str:
    """Render the output bundle name from ``[build].artifact_name``."""
    if options.artifact_name is None:
        return f"{project.name}.app" if app_bundle else f"{project.name}-fast"
    tokens = {
        "name": project.name,
        "version": app_version(project) or "0.0.0",
        "platform": _platform_token(),
        "arch": _arch_token(),
        "format": "app" if app_bundle else "dir",
    }
    try:
        rendered = options.artifact_name.format(**tokens)
    except (KeyError, IndexError, ValueError) as exc:
        raise RuntimeError(
            f"invalid [build].artifact_name template: {options.artifact_name!r}: {exc}"
        ) from exc
    if app_bundle and not rendered.endswith(".app"):
        rendered += ".app"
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
    no_sign: bool = False,
    log: LogFn | None = None,
) -> Path:
    """Build a directory bundle, or a macOS ``.app`` when requested."""
    started = time.perf_counter()
    if app_bundle and sys.platform != "darwin":
        raise RuntimeError("macOS .app bundles are only supported on macOS")
    assets = project.frontend_dist
    if not (assets / "index.html").is_file():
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
    plan = resolve_dependencies(project, options, log=log)

    runtime_dir = ensure_runtime(log=log)
    launcher = build_launcher(log=log)

    out_dir = project.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    layout = "macos_app" if app_bundle else "directory"
    bundle_format = "app" if app_bundle else "dir"
    bundle_name = render_artifact_name(project, options, app_bundle=app_bundle)
    final_dir = (out_dir / bundle_name).resolve()
    if (
        final_dir.parent != out_dir.resolve()
        or final_dir == project.root.resolve()
        or final_dir == out_dir.resolve()
    ):
        raise RuntimeError(f"refusing unsafe bundle output path: {final_dir}")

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
        shutil.copytree(
            pywing_source,
            site_packages / "pywing",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "templates"),
        )
        copy_dependencies(plan, site_packages, log=log)
        runtime_hooks = install_runtime_hooks(plan.runtime_hooks, site_packages)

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

        launcher_name = launcher_filename(project.name)
        launcher_dest = (
            macos_dir / launcher_name if app_bundle else staging / launcher_name
        )
        assert launcher_dest is not None
        shutil.copy2(launcher, launcher_dest)
        launcher_dest.chmod(
            launcher_dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )

        if options.precompile:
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
            bundle_format=bundle_format,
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
            )

        if app_bundle:
            # The manifest lives inside the sealed bundle, so write it before
            # signing; after_sign runs after signing for notarization/stapling.
            manifest_path = _write_manifest()
            say(
                log,
                f"[fast] manifest: {manifest_path.relative_to(staging).as_posix()}",
            )
            sign_macos_app(staging, signing_config, log=log)
            _run_build_hooks(
                project,
                options.after_sign,
                "after_sign",
                staging,
                bundle_format=bundle_format,
                layout=layout,
                log=log,
            )
        else:
            _run_build_hooks(
                project,
                options.after_sign,
                "after_sign",
                staging,
                bundle_format=bundle_format,
                layout=layout,
                log=log,
            )
            manifest_path = _write_manifest()
            say(
                log,
                f"[fast] manifest: {manifest_path.relative_to(staging).as_posix()}",
            )

        if final_dir.exists():
            shutil.rmtree(final_dir)
        os.replace(staging, final_dir)
    finally:
        if staging_root.exists():
            shutil.rmtree(staging_root, ignore_errors=True)

    size = sum(
        path.stat().st_size for path in final_dir.rglob("*") if path.is_file()
    )
    say(
        log,
        f"[fast] bundle ready: {final_dir} ({size / (1024 * 1024):.1f} MB, "
        f"{time.perf_counter() - started:.1f}s)",
    )
    return final_dir
