"""Orchestrate a fast directory bundle build."""

from __future__ import annotations

import compileall
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

from pywing.project import PywingProject

from .bootstrap import install_runtime_hooks, render_bootstrap
from .deps import copy_dependencies, resolve_dependencies
from .files import project_ignore
from .launcher import build_launcher, launcher_filename
from .manifest import write_manifest
from .runtime import (
    LogFn,
    ensure_runtime,
    runtime_python_series,
    say,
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


def build_fast(
    project: PywingProject,
    *,
    console: bool = False,
    log: LogFn | None = None,
) -> Path:
    """Build a directory bundle using the bundled CPython runtime."""
    started = time.perf_counter()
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
    plan = resolve_dependencies(project, options, log=log)

    runtime_dir = ensure_runtime(log=log)
    launcher = build_launcher(log=log)

    out_dir = project.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_name = f"{project.name}-fast"
    final_dir = (out_dir / bundle_name).resolve()
    if (
        final_dir.parent != out_dir.resolve()
        or final_dir == project.root.resolve()
        or final_dir == out_dir.resolve()
    ):
        raise RuntimeError(f"refusing unsafe bundle output path: {final_dir}")

    staging: Path | None = Path(tempfile.mkdtemp(prefix=f".{bundle_name}-", dir=out_dir))
    try:
        shutil.copytree(runtime_dir, staging / "runtime", symlinks=True)

        app_dir = staging / "app"
        shutil.copytree(
            project.root,
            app_dir,
            ignore=project_ignore(project.root, project.output_dir, project.frontend_dist),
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
        (staging / "launcher.conf").write_text(
            "\n".join(conf_lines) + "\n", encoding="utf-8"
        )
        (staging / "bootstrap.py").write_text(
            render_bootstrap(entry_rel, runtime_hooks), encoding="utf-8"
        )

        launcher_name = launcher_filename(project.name)
        launcher_dest = staging / launcher_name
        shutil.copy2(launcher, launcher_dest)
        launcher_dest.chmod(
            launcher_dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )

        if options.precompile:
            _precompile(app_dir, runtime_dir, log=log)

        manifest_path = write_manifest(
            staging,
            project,
            plan,
            entry_rel=entry_rel,
            runtime_hooks=runtime_hooks,
            launcher_name=launcher_name,
            runtime_dir=runtime_dir,
        )
        say(log, f"[fast] manifest: {manifest_path.relative_to(staging).as_posix()}")

        if final_dir.exists():
            shutil.rmtree(final_dir)
        os.replace(staging, final_dir)
        staging = None
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)

    size = sum(
        path.stat().st_size for path in final_dir.rglob("*") if path.is_file()
    )
    say(
        log,
        f"[fast] bundle ready: {final_dir} ({size / (1024 * 1024):.1f} MB, "
        f"{time.perf_counter() - started:.1f}s)",
    )
    return final_dir
