from __future__ import annotations

import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import click

from pauri.project import (
    DEFAULT_TOML,
    is_windows,
    load_project,
    webview2_package_dir,
)

TEMPLATES = Path(__file__).resolve().parent / "templates" / "app"


def _load_project_or_die(project_path: Path | None):
    try:
        return load_project(project_path.resolve() if project_path else None)
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc)) from exc
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


@click.group()
@click.version_option(package_name="pauri")
def main() -> None:
    """pauri — Windows desktop apps with Python + WebView2."""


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
    """Scaffold a new pauri app (Vite frontend + src-pauri backend)."""
    slug = name.strip().replace(" ", "-")
    if not slug or any(ch in slug for ch in r'<>:"/\|?*'):
        raise click.ClickException(f"invalid app name: {name!r}")

    if not TEMPLATES.is_dir():
        raise click.ClickException(
            f"templates missing at {TEMPLATES}. Reinstall pauri (uv sync)."
        )

    target = (parent / slug).resolve()
    if target.exists():
        raise click.ClickException(f"already exists: {target}")

    shutil.copytree(TEMPLATES, target)
    # Template stores backend as src_pauri/*.tmpl (Nuitka-safe); expose src-pauri/.
    stored_backend = target / "src_pauri"
    if stored_backend.is_dir():
        stored_backend.rename(target / "src-pauri")
    tmpl = target / "src-pauri" / "main.py.tmpl"
    if tmpl.is_file():
        tmpl.rename(target / "src-pauri" / "main.py")

    title = name.strip() or slug
    (target / "pauri.toml").write_text(
        DEFAULT_TOML.format(name=slug, title=title),
        encoding="utf-8",
    )

    replacements = {
        "__PAURI_TITLE__": title,
        "__PAURI_NAME__": slug,
    }
    for rel in (
        "src-pauri/main.py",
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
    click.echo("  backend:  src-pauri/")
    click.echo("Next:")
    click.echo(f"  cd {slug}")
    click.echo("  pauri dev          # first run will npm install")
    click.echo("  pauri build        # vite build + Nuitka onefile")
    click.echo("Needs: Node.js + WebView2 Runtime on the machine.")


@main.command("dev")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pauri.toml (default: walk up from cwd).",
)
@click.option(
    "--reload/--no-reload",
    default=True,
    show_default=True,
    help="Restart Python when backend files change (Vite HMR for frontend).",
)
def dev_cmd(project_path: Path | None, reload: bool) -> None:
    """Run Vite + the app in development mode."""
    if not is_windows():
        raise click.ClickException("pauri currently supports Windows only")

    project = _load_project_or_die(project_path)
    click.echo(f"dev: {project.entry} ({project.title})")

    if reload:
        from pauri.devserver import run_with_reload

        try:
            run_with_reload(project, log=click.echo)
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc
        return

    # Single-shot: still start Vite if present, then run entry in-process.
    vite_proc = None
    try:
        if project.has_vite:
            from pauri.frontend import start_vite_dev, stop_process

            vite_proc, url = start_vite_dev(project, log=click.echo)
            os.environ["PAURI_DEV"] = "1"
            os.environ["PAURI_DEV_URL"] = url
            os.environ["PAURI_PROJECT_ROOT"] = str(project.root)

        os.chdir(project.root)
        if str(project.root) not in sys.path:
            sys.path.insert(0, str(project.root))
        runpy.run_path(str(project.entry), run_name="__main__")
    finally:
        if vite_proc is not None:
            from pauri.frontend import stop_process

            stop_process(vite_proc)


@main.command("build")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pauri.toml.",
)
@click.option(
    "--mode",
    type=click.Choice(["onefile", "standalone"], case_sensitive=False),
    default=None,
    help="Override build.mode from pauri.toml.",
)
@click.option(
    "--console/--no-console",
    default=False,
    show_default=True,
    help="Attach a console window (off by default for shipping builds).",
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
    skip_frontend: bool,
) -> None:
    """Build frontend (Vite) then package the app with Nuitka."""
    if not is_windows():
        raise click.ClickException("pauri currently supports Windows only")

    project = _load_project_or_die(project_path)
    build_mode = (mode or project.build_mode).lower()
    out_dir = project.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    if not skip_frontend and (project.root / "package.json").is_file():
        from pauri.frontend import build_frontend

        try:
            build_frontend(project, log=click.echo)
        except Exception as exc:  # noqa: BLE001
            raise click.ClickException(str(exc)) from exc
    elif skip_frontend:
        click.echo("[pauri] skipping frontend build (--skip-frontend)")

    try:
        wv = webview2_package_dir()
    except ImportError as exc:
        raise click.ClickException(
            "WebView2 package missing. Install project deps first (uv sync)."
        ) from exc

    exe_name = f"{project.name}-onefile" if build_mode == "onefile" else project.name
    console_mode = "attach" if console else "disable"

    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        f"--{build_mode}",
        "--assume-yes-for-downloads",
        f"--output-dir={out_dir}",
        f"--output-filename={exe_name}",
        "--include-package=pauri",
        "--include-package-data=pauri",
        "--include-package=WebView2",
        "--include-package-data=WebView2",
        f"--include-data-files={wv / 'Microsoft.Web.WebView2.Core.dll'}=WebView2/Microsoft.Web.WebView2.Core.dll",
        f"--include-data-files={wv / 'Microsoft.Web.WebView2.WinForms.dll'}=WebView2/Microsoft.Web.WebView2.WinForms.dll",
        f"--include-data-files={wv / 'runtimes' / 'win-x64' / 'native' / 'WebView2Loader.dll'}=WebView2/runtimes/win-x64/native/WebView2Loader.dll",
        f"--include-data-files={wv / '__init__.py'}=WebView2/__init__.py",
        "--include-package=clr_loader",
        "--include-module=clr",
        "--include-module=pythonnet",
        "--include-module=pythoncom",
        "--include-module=pywintypes",
        "--include-module=win32api",
        "--include-module=win32con",
        "--include-module=win32gui",
        "--include-module=win32timezone",
        # Templates are only for `pauri new`; skip compiling/bundling them into apps.
        "--nofollow-import-to=pauri.templates",
        "--noinclude-data-files=pauri/templates/**",
        # Keep onefile lean; target machines already have VC++ runtime.
        "--include-windows-runtime-dlls=no",
        f"--windows-console-mode={console_mode}",
    ]

    # Bundle Vite output (or legacy static dir) next to the app.
    assets = project.ui_dir
    if assets is not None:
        dest = assets.name
        cmd.append(f"--include-data-dir={assets}={dest}")
        click.echo(f"[pauri] bundling UI: {assets.name}/")
    else:
        click.echo(
            "Warning: no frontend dist found "
            f"(expected {project.frontend_dist.name}/index.html). "
            "Packaged app may open blank. Run without --skip-frontend, "
            "or build the frontend first."
        )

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

    if build_mode == "onefile":
        artifact = out_dir / f"{exe_name}.exe"
    else:
        artifact = out_dir / f"{project.entry.stem}.dist" / f"{exe_name}.exe"

    if artifact.is_file():
        mb = artifact.stat().st_size / (1024 * 1024)
        click.echo(f"Built {artifact} ({mb:.2f} MB)")
        if not console:
            click.echo("Tip: use --console if the window fails to open and you need logs.")
    else:
        click.echo(f"Build finished. Output under {out_dir}")


@main.command("init")
@click.option("--force", is_flag=True, help="Overwrite pauri.toml if it exists.")
def init_cmd(force: bool) -> None:
    """Create a pauri.toml in the current directory (without scaffolding files)."""
    root = Path.cwd()
    target = root / "pauri.toml"
    if target.exists() and not force:
        raise click.ClickException("pauri.toml already exists (use --force)")
    target.write_text(
        DEFAULT_TOML.format(name=root.name, title=root.name),
        encoding="utf-8",
    )
    click.echo(f"Wrote {target}")


if __name__ == "__main__":
    main()
