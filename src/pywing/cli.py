from __future__ import annotations

import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import click

from pywing.project import DEFAULT_TOML, load_project

TEMPLATES = Path(__file__).resolve().parent / "templates" / "app"


def _echo_safe(message: str = "", *, err: bool = False) -> None:
    """Echo without crashing on console code pages that cannot encode a char."""
    try:
        click.echo(message, err=err)
    except UnicodeEncodeError:
        stream = click.get_text_stream("stderr" if err else "stdout")
        encoding = getattr(stream, "encoding", None) or "utf-8"
        safe = message.encode(encoding, errors="replace").decode(
            encoding, errors="replace"
        )
        click.echo(safe, err=err)


def _load_project_or_die(project_path: Path | None):
    try:
        return load_project(project_path.resolve() if project_path else None)
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc)) from exc
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


@click.group()
@click.version_option(package_name="pywing")
def main() -> None:
    """pywing — native desktop apps with Python and a web frontend."""


@main.command("new")
@click.argument("name")
@click.option(
    "--path",
    "parent",
    type=click.Path(file_okay=False, path_type=Path),
    default=".",
    show_default=True,
    help="Directory in which to create the app folder.",
)
def new_cmd(name: str, parent: Path) -> None:
    """Scaffold a new pywing app (Vite frontend + src-pywing backend)."""
    slug = name.strip().replace(" ", "-")
    if not slug or any(ch in slug for ch in r'<>:"/\|?*'):
        raise click.ClickException(f"invalid app name: {name!r}")

    if not TEMPLATES.is_dir():
        raise click.ClickException(
            f"templates missing at {TEMPLATES}. Reinstall pywing (uv sync)."
        )

    target = (parent / slug).resolve()
    if target.exists():
        raise click.ClickException(f"already exists: {target}")

    shutil.copytree(TEMPLATES, target)
    # Template stores backend as src_pywing/*.tmpl (Nuitka-safe); expose src-pywing/.
    stored_backend = target / "src_pywing"
    if stored_backend.is_dir():
        stored_backend.rename(target / "src-pywing")
    tmpl = target / "src-pywing" / "main.py.tmpl"
    if tmpl.is_file():
        tmpl.rename(target / "src-pywing" / "main.py")

    title = name.strip() or slug
    (target / "pywing.toml").write_text(
        DEFAULT_TOML.format(name=slug, title=title),
        encoding="utf-8",
    )

    replacements = {
        "__PYWING_TITLE__": title,
        "__PYWING_NAME__": slug,
    }
    for rel in (
        "src-pywing/main.py",
        "index.html",
        "src/main.js",
        "package.json",
    ):
        path = target / rel
        text = path.read_text(encoding="utf-8")
        for old, new in replacements.items():
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")

    click.echo(f"Created {target}")
    click.echo("  frontend: package.json + Vite (index.html, src/)")
    click.echo("  backend:  src-pywing/")
    click.echo("Next:")
    click.echo(f"  cd {slug}")
    click.echo("  pyw dev          # first run will npm install")
    click.echo("  pyw build        # vite build + Nuitka onefile")
    click.echo("Needs: Node.js and a supported desktop OS (Windows or macOS).")


@main.command("dev")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml (default: walk up from cwd).",
)
@click.option(
    "--reload/--no-reload",
    default=True,
    show_default=True,
    help="Restart Python when backend files change (Vite HMR for frontend).",
)
def dev_cmd(project_path: Path | None, reload: bool) -> None:
    """Run Vite + the app in development mode."""
    if sys.platform not in {"win32", "darwin"} and not sys.platform.startswith(
        "linux"
    ):
        raise click.ClickException(
            "pywing currently supports Windows, macOS, and Linux"
        )

    project = _load_project_or_die(project_path)
    click.echo(f"dev: {project.entry} ({project.title})")

    if reload:
        from pywing.devserver import run_with_reload

        try:
            run_with_reload(project, log=_echo_safe)
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc
        return

    # Single-shot: still start Vite if present, then run entry in-process.
    vite_proc = None
    try:
        if project.has_vite:
            from pywing.frontend import start_vite_dev, stop_process

            vite_proc, url = start_vite_dev(project, log=_echo_safe)
            os.environ["PYWING_DEV"] = "1"
            os.environ["PYWING_DEV_URL"] = url
            os.environ["PYWING_PROJECT_ROOT"] = str(project.root)

        os.chdir(project.root)
        if str(project.root) not in sys.path:
            sys.path.insert(0, str(project.root))
        runpy.run_path(str(project.entry), run_name="__main__")
    finally:
        if vite_proc is not None:
            from pywing.frontend import stop_process

            stop_process(vite_proc)


@main.command("build")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml.",
)
@click.option(
    "--mode",
    type=click.Choice(["onefile", "standalone"], case_sensitive=False),
    default=None,
    help="Override build.mode from pywing.toml.",
)
@click.option(
    "--console/--no-console",
    default=False,
    show_default=True,
    help="Attach a console window (Windows; macOS .app bundles only).",
)
@click.option(
    "--app",
    "app_bundle",
    is_flag=True,
    help="macOS only: wrap the build in a .app bundle (for release).",
)
@click.option(
    "--full-package",
    is_flag=True,
    help="Bundle the whole pywing package instead of only imported modules.",
)
@click.option(
    "--skip-frontend",
    is_flag=True,
    help="Skip npm/vite build (use existing dist-frontend).",
)
def build_cmd(
    project_path: Path | None,
    mode: str | None,
    console: bool,
    app_bundle: bool,
    full_package: bool,
    skip_frontend: bool,
) -> None:
    """Build frontend (Vite) then package the app with Nuitka."""
    if sys.platform not in {"win32", "darwin"} and not sys.platform.startswith(
        "linux"
    ):
        raise click.ClickException(
            "pywing currently supports Windows, macOS, and Linux"
        )
    if app_bundle and sys.platform != "darwin":
        raise click.ClickException("--app is only supported on macOS")

    project = _load_project_or_die(project_path)
    build_mode = (mode or project.build_mode).lower()
    out_dir = project.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    if not skip_frontend and (project.root / "package.json").is_file():
        from pywing.frontend import build_frontend

        try:
            build_frontend(project, log=_echo_safe)
        except Exception as exc:  # noqa: BLE001
            raise click.ClickException(str(exc)) from exc
    elif skip_frontend:
        click.echo("[pywing] skipping frontend build (--skip-frontend)")

    exe_name = f"{project.name}-onefile" if build_mode == "onefile" else project.name

    from pywing.plugins.config import plugin_import_targets

    try:
        plugin_modules = plugin_import_targets(project.plugins)
    except ValueError as exc:
        raise click.ClickException(f"invalid [plugins] config: {exc}") from exc

    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        "--assume-yes-for-downloads",
        f"--output-dir={out_dir}",
        f"--output-filename={exe_name}",
        # Default: only modules the app actually imports (smaller executable).
        # --full-package is the escape hatch for dynamic imports.
        *(["--include-package=pywing"] if full_package else []),
        "--include-package-data=pywing",
        # Plugins loaded dynamically from pywing.toml are invisible to static
        # analysis, so include exactly the modules the config references.
        *[f"--include-module={module}" for module in plugin_modules],
        # Templates are only for `pyw new`; skip compiling/bundling them into apps.
        "--nofollow-import-to=pywing.templates",
        "--noinclude-data-files=pywing/templates/**",
    ]

    if sys.platform == "win32":
        native_bin = Path(__file__).resolve().parent / "platforms" / "win" / "bin"
        native_dll = native_bin / "pywing_native.dll"
        if not native_dll.is_file():
            raise click.ClickException(
                f"Native shim missing: {native_dll}\n"
                "Build it with scripts/build_native.bat."
            )
        console_mode = "attach" if console else "disable"
        cmd.extend(
            [
                f"--{build_mode}",
                f"--include-data-files={native_dll}=pywing/platforms/win/bin/pywing_native.dll",
                f"--include-data-files={native_bin / 'WebView2Loader.dll'}=pywing/platforms/win/bin/WebView2Loader.dll",
                "--include-module=pythoncom",
                "--include-module=pywintypes",
                "--include-module=win32api",
                "--include-module=win32clipboard",
                "--include-module=win32con",
                "--include-module=win32gui",
                "--include-module=win32timezone",
                # Keep onefile lean; target machines already have VC++ runtime.
                "--include-windows-runtime-dlls=no",
                f"--windows-console-mode={console_mode}",
            ]
        )
    elif sys.platform == "darwin":
        # macOS default is a single self-extracting binary, like Windows
        # onefile. --app wraps the build in a .app bundle for release; a bundle
        # needs it for Dock activation, high-DPI rendering and Finder launches,
        # and Nuitka lays it out like a standalone distribution.
        cmd.extend(
            [
                "--include-package=pywing.platforms.mac",
                "--include-package=objc",
                "--include-package=AppKit",
                "--include-package=Foundation",
                "--include-package=WebKit",
            ]
        )
        if app_bundle:
            cmd.extend(
                [
                    f"--mode={'app' if build_mode == 'onefile' else 'app-dist'}",
                    f"--output-folder-name={exe_name}.app",
                    f"--macos-app-name={project.title}",
                    "--macos-app-mode=gui",
                    f"--macos-app-console-mode={'force' if console else 'disable'}",
                ]
            )
        else:
            cmd.append(f"--{build_mode}")
            # Nuitka's options-nanny refuses to compile PyObjC's Foundation
            # outside app mode; pywing's backend is tested without a bundle.
            cmd.append("--disable-plugin=options-nanny")
            if build_mode == "standalone":
                cmd.append(f"--output-folder-name={exe_name}.dist")
    else:
        # Linux: self-extracting onefile / standalone folder. GTK + WebKitGTK
        # come from the system (PyGObject); do not pull macOS PyObjC packages.
        cmd.extend(
            [
                f"--{build_mode}",
                "--include-package=pywing.platforms.linux",
            ]
        )
        if build_mode == "standalone":
            cmd.append(f"--output-folder-name={exe_name}.dist")

    # Bundle Vite output (or legacy static dir) next to the app.
    assets = project.ui_dir
    if assets is not None:
        dest = assets.name
        cmd.append(f"--include-data-dir={assets}={dest}")
        click.echo(f"[pywing] bundling UI: {assets.name}/")
    else:
        click.echo(
            "Warning: no frontend dist found "
            f"(expected {project.frontend_dist.name}/index.html). "
            "Packaged app may open blank. Run without --skip-frontend, "
            "or build the frontend first."
        )

    # Packaged App() reads window defaults from pywing.toml when kwargs are omitted.
    toml_path = project.root / "pywing.toml"
    if toml_path.is_file():
        cmd.append(f"--include-data-files={toml_path}=pywing.toml")

    cmd.append(str(project.entry))

    click.echo("Running Nuitka:")
    click.echo("  " + " ".join(cmd))
    try:
        subprocess.run(cmd, check=True, cwd=project.root)
    except FileNotFoundError as exc:
        raise click.ClickException(
            "nuitka not found. Install with: uv sync --group dev"
        ) from exc
    except subprocess.CalledProcessError as exc:
        raise click.ClickException(f"nuitka failed with exit code {exc.returncode}") from exc

    if sys.platform == "darwin":
        if app_bundle:
            artifact = out_dir / f"{exe_name}.app"
        elif build_mode == "onefile":
            artifact = out_dir / exe_name
        else:
            artifact = out_dir / f"{exe_name}.dist" / exe_name
    elif sys.platform == "win32":
        if build_mode == "onefile":
            artifact = out_dir / f"{exe_name}.exe"
        else:
            artifact = out_dir / f"{project.entry.stem}.dist" / f"{exe_name}.exe"
    elif build_mode == "onefile":
        artifact = out_dir / exe_name
    else:
        artifact = out_dir / f"{exe_name}.dist" / exe_name

    if artifact.is_file():
        size = artifact.stat().st_size
    elif artifact.is_dir():
        size = sum(path.stat().st_size for path in artifact.rglob("*") if path.is_file())
    else:
        size = 0

    if size:
        mb = size / (1024 * 1024)
        click.echo(f"Built {artifact} ({mb:.2f} MB)")
        if not console and sys.platform == "win32":
            click.echo("Tip: use --console if the window fails to open and you need logs.")
        elif sys.platform.startswith("linux"):
            click.echo(
                "Note: the binary still needs system GTK 3 + WebKitGTK "
                "(gir1.2-gtk-3.0, gir1.2-webkit2-4.1 / distro equivalents)."
            )
    else:
        click.echo(f"Build finished. Output under {out_dir}")


@main.command("init")
@click.option("--force", is_flag=True, help="Overwrite pywing.toml if it exists.")
def init_cmd(force: bool) -> None:
    """Create a pywing.toml in the current directory (without scaffolding files)."""
    root = Path.cwd()
    target = root / "pywing.toml"
    if target.exists() and not force:
        raise click.ClickException("pywing.toml already exists (use --force)")
    target.write_text(
        DEFAULT_TOML.format(name=root.name, title=root.name),
        encoding="utf-8",
    )
    click.echo(f"Wrote {target}")


@main.group()
def plugin() -> None:
    """Inspect plugins."""


def _plugin_row_label(row: dict) -> str:
    extra: list[str] = []
    if row.get("kind") == "custom":
        extra.append("custom")
    if row.get("factory"):
        extra.append(f"factory={row['factory']}")
    for key, value in (row.get("options") or {}).items():
        extra.append(f"{key}={json.dumps(value, ensure_ascii=False)}")
    if not row.get("configured"):
        status = "not configured"
    elif row.get("enabled"):
        status = "enabled"
    else:
        status = "disabled"
    return status + (f" ({', '.join(extra)})" if extra else "")


@plugin.command("list")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml (default: walk up from cwd).",
)
@click.option("--json", "as_json", is_flag=True, help="Print machine-readable JSON.")
def plugin_list_cmd(project_path: Path | None, as_json: bool) -> None:
    """List built-in plugins and the project's plugin configuration."""
    from pywing.plugins.config import (
        BUILTIN_DESCRIPTIONS,
        BUILTIN_PLUGINS,
        plugin_overview,
    )
    from pywing.project import try_load_project

    if project_path is not None:
        project = _load_project_or_die(project_path)
    else:
        project = try_load_project()

    try:
        rows = plugin_overview(project.plugins if project is not None else None)
    except ValueError as exc:
        raise click.ClickException(f"invalid [plugins] config: {exc}") from exc

    if as_json:
        payload = {
            "builtins": [
                {"name": name, "description": BUILTIN_DESCRIPTIONS[name]}
                for name in sorted(BUILTIN_PLUGINS)
            ],
            "project": None
            if project is None
            else {"root": str(project.root), "plugins": rows},
        }
        click.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    width = max(
        [len(name) for name in BUILTIN_PLUGINS]
        + [len(str(row["name"])) for row in rows]
    )
    click.echo("Built-in plugins:")
    for name in sorted(BUILTIN_PLUGINS):
        click.echo(f"  {name:<{width}}  {BUILTIN_DESCRIPTIONS[name]}")
    if project is None:
        click.echo("")
        click.echo("No pywing.toml found; pass --path <app> to inspect a project.")
        return
    click.echo("")
    click.echo(f"Project: {project.root}")
    for row in rows:
        click.echo(f"  {row['name']:<{width}}  {_plugin_row_label(row)}")


if __name__ == "__main__":
    main()
