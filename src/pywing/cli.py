from __future__ import annotations

import json
import os
import runpy
import shutil
import sys
from pathlib import Path
from typing import Any, Callable, TextIO, cast

import click

from pywing.project import DEFAULT_TOML, load_project

TEMPLATES = Path(__file__).resolve().parent / "templates" / "app"
TEMPLATE_FRONTENDS = Path(__file__).resolve().parent / "templates" / "frontend"

# Top-level files/dirs written by scaffolding (excluding .gitignore, which is merged).
_SCAFFOLD_ROOT_FILES = (
    "package.json",
    "vite.config.js",
    "index.html",
    "pywing.toml",
    "tsconfig.json",
)
_SCAFFOLD_ROOT_DIRS = (
    "src-pywing",
    "src_pywing",
)
_SCAFFOLD_SRC_SHARED_FILES = (
    "style.css",
    "assets/mascot.png",
    "assets/logo.svg",
)
_SCAFFOLD_SRC_TS_FILES = ("main.ts", "vite-env.d.ts")
_SCAFFOLD_SRC_JS_FILES = ("main.js",)


def _echo_safe(message: str = "", *, err: bool = False) -> None:
    """Echo without crashing on console code pages that cannot encode a char."""
    try:
        click.echo(message, err=err)
    except UnicodeEncodeError:
        get_text_stream = cast(
            Callable[[str], TextIO], click.get_text_stream
        )
        stream = get_text_stream("stderr" if err else "stdout")
        encoding = getattr(stream, "encoding", None) or "utf-8"
        safe = message.encode(encoding, errors="replace").decode(
            encoding, errors="replace"
        )
        try:
            stream.write(safe + "\n")
            stream.flush()
        except UnicodeEncodeError:
            # Last resort: ASCII-only output can be written to any code page.
            click.echo(message.encode("ascii", errors="replace").decode("ascii"), err=err)


def _load_project_or_die(project_path: Path | None):
    try:
        return load_project(project_path.resolve() if project_path else None)
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc)) from exc
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc


def _normalize_app_name(name: str) -> str:
    slug = name.strip().replace(" ", "-")
    if not slug or any(ch in slug for ch in r'<>:"/\|?*'):
        raise click.ClickException(f"invalid app name: {name!r}")
    return slug


def _find_scaffold_conflicts(target: Path, *, use_ts: bool = True) -> list[str]:
    """Return relative paths that would be overwritten by scaffolding."""
    conflicts: list[str] = []
    root_files = list(_SCAFFOLD_ROOT_FILES)
    if not use_ts:
        root_files.remove("tsconfig.json")
    for name in root_files:
        if (target / name).exists():
            conflicts.append(name)
    for name in _SCAFFOLD_ROOT_DIRS:
        if (target / name).exists():
            conflicts.append(name)
    src_files = (
        list(_SCAFFOLD_SRC_SHARED_FILES)
        + (list(_SCAFFOLD_SRC_TS_FILES) if use_ts else list(_SCAFFOLD_SRC_JS_FILES))
    )
    for name in src_files:
        rel = f"src/{name}"
        if (target / rel).exists():
            conflicts.append(rel)
    return conflicts


def _merge_gitignore(target: Path) -> None:
    """Write or merge the template .gitignore without clobbering existing entries."""
    template_gi = TEMPLATES / ".gitignore"
    if not template_gi.is_file():
        return
    dest = target / ".gitignore"
    template_text = template_gi.read_text(encoding="utf-8")
    if not dest.exists():
        dest.write_text(template_text, encoding="utf-8")
        return
    existing = dest.read_text(encoding="utf-8")
    existing_lines = set(existing.splitlines())
    to_add = [
        line
        for line in template_text.splitlines()
        if line and line not in existing_lines
    ]
    if not to_add:
        return
    suffix = "" if existing.endswith("\n") or not existing else "\n"
    dest.write_text(
        existing + suffix + "\n".join(to_add) + "\n",
        encoding="utf-8",
    )


def _copy_template_tree(src: Path, dest: Path) -> None:
    """Copy a template directory, merging into an existing dest without clobbering."""
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        child = dest / item.name
        if item.is_dir():
            _copy_template_tree(item, child)
        else:
            if child.exists():
                raise click.ClickException(f"refusing to overwrite existing file: {child}")
            shutil.copy2(item, child)


def _scaffold_into(
    target: Path, *, name: str, title: str, use_ts: bool = True
) -> None:
    """Copy the Vite + src-pywing template into an existing directory."""
    if not TEMPLATES.is_dir():
        raise click.ClickException(
            f"templates missing at {TEMPLATES}. Reinstall pywing (uv sync)."
        )

    for item in TEMPLATES.iterdir():
        if item.name == ".gitignore":
            continue
        dest = target / item.name
        if item.is_dir():
            _copy_template_tree(item, dest)
        else:
            if dest.exists():
                raise click.ClickException(
                    f"refusing to overwrite existing file: {dest}"
                )
            shutil.copy2(item, dest)

    _merge_gitignore(target)

    # Template stores backend as src_pywing/*.tmpl; expose src-pywing/.
    stored_backend = target / "src_pywing"
    if stored_backend.is_dir():
        stored_backend.rename(target / "src-pywing")
    tmpl = target / "src-pywing" / "main.py.tmpl"
    if tmpl.is_file():
        tmpl.rename(target / "src-pywing" / "main.py")

    (target / "pywing.toml").write_text(
        DEFAULT_TOML.format(name=name, title=title),
        encoding="utf-8",
    )

    (target / "src").mkdir(parents=True, exist_ok=True)
    if use_ts:
        shutil.copy2(
            TEMPLATE_FRONTENDS / "ts" / "main.ts", target / "src" / "main.ts"
        )
        shutil.copy2(
            TEMPLATE_FRONTENDS / "ts" / "vite-env.d.ts",
            target / "src" / "vite-env.d.ts",
        )
        shutil.copy2(
            TEMPLATE_FRONTENDS / "ts" / "tsconfig.json",
            target / "tsconfig.json",
        )
    else:
        shutil.copy2(
            TEMPLATE_FRONTENDS / "js" / "main.js", target / "src" / "main.js"
        )
        pkg_path = target / "package.json"
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        if isinstance(pkg.get("scripts"), dict):
            pkg["scripts"].pop("typecheck", None)
        if isinstance(pkg.get("devDependencies"), dict):
            pkg["devDependencies"].pop("typescript", None)
        pkg_path.write_text(
            json.dumps(pkg, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    entry = "/src/main.ts" if use_ts else "/src/main.js"
    replacements = {
        "__PYWING_TITLE__": title,
        "__PYWING_NAME__": name,
        "__PYWING_ENTRY__": entry,
    }
    for rel in (
        "src-pywing/main.py",
        "index.html",
        "src/main.ts" if use_ts else "src/main.js",
        "package.json",
    ):
        path = target / rel
        text = path.read_text(encoding="utf-8")
        for old, new in replacements.items():
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8", newline="\n")

    if use_ts:
        from pywing.ipc_codegen import run_codegen_subprocess, write_types_file

        payload = run_codegen_subprocess(
            target, target / "src-pywing" / "main.py"
        )
        write_types_file(target / "src" / "generated" / "pywing.ts", payload["code"])

    from pywing.skills import install_skills

    install_skills(target)


def _echo_scaffold_next_steps(
    target: Path, *, cd_into: str | None = None, use_ts: bool = True
) -> None:
    click.echo(f"Created {target}")
    kind = "TypeScript" if use_ts else "JavaScript"
    click.echo(f"  frontend: package.json + Vite ({kind}, index.html, src/)")
    click.echo("  backend:  src-pywing/")
    click.echo("  agent skills: .agents/skills/pywing-skills + .claude/skills/pywing-skills")
    click.echo("Next:")
    if cd_into:
        click.echo(f"  cd {cd_into}")
    click.echo("  pyw dev          # first run will npm install")
    if use_ts:
        click.echo("  npm run typecheck  # strict TypeScript check")
    click.echo("  pyw build        # vite build + fastbuild bundle")
    click.echo(
        "Needs: Node.js and a supported desktop OS (Windows, macOS, or Linux)."
    )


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
@click.option(
    "--ts/--js",
    "use_ts",
    default=True,
    show_default=True,
    help="Frontend template language: TypeScript with typed IPC (default) or JavaScript.",
)
def new_cmd(name: str, parent: Path, use_ts: bool) -> None:
    """Scaffold a new pywing app into a subdirectory (Vite + src-pywing)."""
    slug = _normalize_app_name(name)
    target = (parent / slug).resolve()
    if target.exists():
        raise click.ClickException(f"already exists: {target}")

    target.mkdir(parents=False)
    try:
        _scaffold_into(target, name=slug, title=name.strip() or slug, use_ts=use_ts)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise

    _echo_scaffold_next_steps(target, cd_into=slug, use_ts=use_ts)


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
@click.option(
    "--no-types",
    "no_types",
    is_flag=True,
    help="Disable automatic pyw types generation (default: on when output file exists or [ipc].auto_generate=true).",
)
def dev_cmd(project_path: Path | None, reload: bool, no_types: bool) -> None:
    """Run Vite + the app in development mode."""
    if sys.platform not in {"win32", "darwin"} and not sys.platform.startswith(
        "linux"
    ):
        raise click.ClickException(
            "pywing currently supports Windows, macOS, and Linux"
        )

    project = _load_project_or_die(project_path)
    click.echo("")
    click.echo(f"  pywing dev  /  {project.title}")
    if project.is_native_ui:
        click.echo("  frontend    native UI (no Vite)")
    else:
        click.echo(f"  frontend    {project.dev_url}  (Vite HMR)")
    click.echo(f"  backend     {project.entry}  (auto-restart on save)")
    click.echo("")

    from pywing.ipc_codegen import (
        _project_types_out,
        run_codegen_subprocess,
        should_auto_generate,
        write_types_file,
    )

    types_target = _project_types_out(project.root)
    try:
        auto_types = (not no_types) and should_auto_generate(project.root, types_target)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    def _refresh_dev_types() -> None:
        payload = run_codegen_subprocess(project.root, project.entry)
        changed = write_types_file(types_target, payload["code"])
        if changed:
            _echo_safe(f"[pywing dev] typed IPC types updated: {types_target}")

    if auto_types:
        try:
            _refresh_dev_types()
        except Exception as exc:  # noqa: BLE001 — keep dev running on intermediate bad annotations
            _echo_safe(f"[pywing dev] typed IPC types generation skipped: {exc}")

    if sys.platform in {"win32", "darwin"}:
        from pywing.host.launcher import run_native_dev

        try:
            run_native_dev(
                project,
                reload=reload,
                log=_echo_safe,
                on_python_change=_refresh_dev_types if auto_types else None,
            )
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc
        return

    if reload:
        from pywing.devserver import run_with_reload

        try:
            run_with_reload(
                project,
                log=_echo_safe,
                on_python_change=_refresh_dev_types if auto_types else None,
            )
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc
        return

    # Single-shot: still start Vite if present, then run entry in-process.
    vite_proc = None
    try:
        os.environ["PYWING_DEV"] = "1"
        os.environ["PYWING_PROJECT_ROOT"] = str(project.root)
        if project.uses_dev_server:
            from pywing.frontend import start_vite_dev, stop_process

            vite_proc, url = start_vite_dev(project, log=_echo_safe)
            os.environ["PYWING_DEV_URL"] = url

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
    "--console/--no-console",
    default=False,
    show_default=True,
    help="Attach a console window (Windows; macOS .app bundles only).",
)
@click.option(
    "--bundle",
    "bundle_format",
    type=click.Choice(["dir", "app", "dmg", "zip", "installer"]),
    default=None,
    help=(
        "Bundle format override. Defaults to [build].bundle (default: 'dir'). "
        "'app'/'dmg' are macOS only; 'zip' is macOS/Windows; 'installer' is "
        "Windows only."
    ),
)
@click.option(
    "--skip-frontend",
    is_flag=True,
    help="Skip npm/vite build (use existing dist-frontend).",
)
@click.option(
    "--no-sign",
    is_flag=True,
    help="Skip macOS code signing and notarization for .app/.dmg/.zip builds.",
)
@click.option(
    "--no-types",
    "no_types",
    is_flag=True,
    help="Skip automatic typed IPC code generation before building.",
)
def build_cmd(
    project_path: Path | None,
    console: bool,
    bundle_format: str | None,
    skip_frontend: bool,
    no_sign: bool,
    no_types: bool,
) -> None:
    """Build frontend (Vite) then package the app with fastbuild."""
    if sys.platform not in {"win32", "darwin"} and not sys.platform.startswith(
        "linux"
    ):
        raise click.ClickException(
            "pywing currently supports Windows, macOS, and Linux"
        )

    project = _load_project_or_die(project_path)
    if bundle_format is not None:
        selected_bundle = bundle_format
        bundle_source = f"--bundle {selected_bundle}"
    else:
        selected_bundle = project.fast_options.bundle
        bundle_source = f'[build].bundle = "{selected_bundle}"'
    if selected_bundle in {"app", "dmg"} and sys.platform != "darwin":
        raise click.ClickException(
            f"{bundle_source} is only supported on macOS"
        )
    if selected_bundle == "zip" and sys.platform not in {"darwin", "win32"}:
        raise click.ClickException(
            f"{bundle_source} is only supported on macOS and Windows"
        )
    if selected_bundle == "installer" and sys.platform != "win32":
        raise click.ClickException(
            f"{bundle_source} is only supported on Windows"
        )
    project.output_dir.mkdir(parents=True, exist_ok=True)

    if not no_types:
        from pywing.ipc_codegen import auto_generate_types

        try:
            ran, _ = auto_generate_types(project)
        except Exception as exc:  # noqa: BLE001
            raise click.ClickException(
                f"typed IPC generation failed (pass --no-types to skip): {exc}"
            ) from exc
        if ran:
            click.echo("[pywing] typed IPC types checked and updated")

    if project.is_native_ui and not skip_frontend:
        skip_frontend = True
        click.echo("[pywing] native UI app; skipping frontend build")
    if not skip_frontend and project.before_build_command:
        from pywing.frontend import build_frontend

        try:
            build_frontend(project, log=_echo_safe)
        except Exception as exc:  # noqa: BLE001
            raise click.ClickException(str(exc)) from exc
    elif skip_frontend:
        click.echo("[pywing] skipping frontend build (--skip-frontend)")
    elif not project.before_build_command:
        click.echo(
            "[pywing] no before_build_command configured; skipping frontend build"
        )

    from pywing.fastbuild import build_fast

    try:
        bundle = build_fast(
            project,
            console=console,
            bundle_format=selected_bundle,
            no_sign=no_sign,
            log=_echo_safe,
        )
    except Exception as exc:  # noqa: BLE001
        raise click.ClickException(str(exc)) from exc
    if bundle.is_file():
        size = bundle.stat().st_size
    else:
        size = sum(
            path.stat().st_size for path in bundle.rglob("*") if path.is_file()
        )
    click.echo(f"Built {bundle} ({size / (1024 * 1024):.2f} MB)")
    if not console and sys.platform == "win32":
        click.echo(
            "Tip: use --console if the window fails to open and you need logs."
        )
    elif sys.platform.startswith("linux"):
        click.echo(
            "Note: the binary still needs system GTK 3 + WebKitGTK "
            "(gir1.2-gtk-3.0, gir1.2-webkit2-4.1 / distro equivalents)."
        )


@main.command("update-keygen")
@click.option(
    "--out-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help=(
        "Directory for pywing-update.key and pywing-update.pub "
        "(default: ~/.pywing/keys, outside the project)."
    ),
)
@click.option(
    "--force",
    is_flag=True,
    help="Overwrite existing key files (rotating keys breaks updates for installed apps).",
)
def update_keygen_cmd(out_dir: Path | None, force: bool) -> None:
    """Generate an Ed25519 key pair for signing pywing update manifests."""
    from pywing.update_manifest import generate_keypair

    try:
        private_b64, public_b64 = generate_keypair()
    except RuntimeError as exc:
        raise click.ClickException(str(exc)) from exc

    target_dir = (out_dir or (Path.home() / ".pywing" / "keys")).resolve()
    private_path = target_dir / "pywing-update.key"
    public_path = target_dir / "pywing-update.pub"
    if not force:
        for existing in (private_path, public_path):
            if existing.exists():
                raise click.ClickException(
                    f"refusing to overwrite existing key file: {existing} "
                    "(pass --force to rotate keys; installed apps pinned to the old "
                    "public key will not trust feeds signed by the new key)"
                )

    target_dir.mkdir(parents=True, exist_ok=True)
    private_path.write_text(private_b64 + "\n", encoding="utf-8")
    try:
        private_path.chmod(0o600)
    except OSError:
        pass
    public_path.write_text(public_b64 + "\n", encoding="utf-8")

    _echo_safe(f"Private key written to: {private_path} (keep secret; never commit or bundle)")
    _echo_safe(f"Public key written to:  {public_path}")
    _echo_safe("")
    _echo_safe("Add the updater plugin and public key to pywing.toml:")
    _echo_safe("[plugins.updater]")
    _echo_safe('url = "https://github.com/OWNER/REPO/releases/latest/download/"')
    _echo_safe(f'public_key = "{public_b64}"')
    _echo_safe('version = "0.1.0"  # optional when pyproject.toml [project].version is set')
    _echo_safe("")
    _echo_safe(f"To sign builds locally, set PYWING_UPDATE_PRIVATE_KEY_FILE={private_path}")
    _echo_safe("or set PYWING_UPDATE_PRIVATE_KEY to the private key base64 in CI secrets.")
    _echo_safe('Requires the optional dependency: pip install "pywing[updater]".')
    _echo_safe(
        "After signing a build, publish installer + manifest atomically with: "
        "pyw update-publish --repo OWNER/REPO"
    )


@main.command("update-publish")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml.",
)
@click.option(
    "--dist-dir",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="Directory holding signed update-*.json and installers (default: [build] output_dir).",
)
@click.option(
    "--repo",
    default=None,
    help="GitHub repository OWNER/REPO (default: github.com updater.url, then GITHUB_REPOSITORY, then git origin).",
)
@click.option("--tag", default=None, help="Release tag (default: v<version>; must match version).")
@click.option("--version", default=None, help="Release version override (default: updater/pyproject version).")
@click.option("--title", default=None, help="Release title (default: tag).")
@click.option("--body", default=None, help="Release notes body (default: CHANGELOG section or manifest notes).")
@click.option(
    "--files",
    "extra_files",
    multiple=True,
    type=click.Path(exists=True, file_okay=True, dir_okay=False, path_type=Path),
    help="Additional release asset files to upload (repeatable; feed JSONs are auto-discovered).",
)
@click.option(
    "--platform",
    "platform_filters",
    multiple=True,
    help="Only publish specific platform/arch feeds, e.g. windows/x64 (repeatable).",
)
@click.option(
    "--draft",
    is_flag=True,
    help="Upload into a draft release and leave it unpublished.",
)
@click.option(
    "--overwrite",
    is_flag=True,
    help="Resume/reuse an existing unpublished draft release for this tag (published releases are never modified).",
)
@click.option(
    "--prerelease",
    is_flag=True,
    help="Mark release as prerelease (default: inferred from PEP 440 version; prereleases are never latest).",
)
@click.option(
    "--latest",
    is_flag=True,
    help="Force make_latest=true (default: true for non-prerelease versions).",
)
@click.option(
    "--target-commitish",
    default=None,
    help="Branch or commit SHA for a newly created tag (defaults to repo default branch).",
)
@click.option("--token", default=None, help="GitHub token (default: GITHUB_TOKEN / GH_TOKEN / gh auth token).")
@click.option(
    "--dry-run",
    is_flag=True,
    help="Validate manifests/signatures/artifacts and print the plan without contacting GitHub.",
)
def update_publish_cmd(
    project_path: Path | None,
    dist_dir: Path | None,
    repo: str | None,
    tag: str | None,
    version: str | None,
    title: str | None,
    body: str | None,
    extra_files: tuple[Path, ...],
    platform_filters: tuple[str, ...],
    draft: bool,
    overwrite: bool,
    prerelease: bool,
    latest: bool,
    target_commitish: str | None,
    token: str | None,
    dry_run: bool,
) -> None:
    """Publish signed update manifests and installers to a GitHub Release atomically.

    Uploads binaries first into a draft release, then uploads update-*.json last,
    and only then publishes the release so `releases/latest/download/` never serves
    a half-uploaded update.
    """
    from pywing.project import find_project_root
    from pywing.update_publish import build_publish_plan, execute_publish_plan

    root = (
        project_path.resolve()
        if project_path is not None
        else (find_project_root() or Path.cwd())
    )
    try:
        plan = build_publish_plan(
            root,
            dist_dir=dist_dir,
            repo=repo,
            tag=tag,
            version=version,
            title=title,
            body=body,
            extra_files=extra_files,
            platform_filters=platform_filters,
            draft=draft,
            overwrite=overwrite,
            prerelease=True if prerelease else None,
            make_latest=True if latest else None,
            target_commitish=target_commitish,
        )
        if dry_run:
            _echo_safe(json.dumps(plan.summary(), indent=2, ensure_ascii=False))
            _echo_safe("Dry run OK: signatures, identity, versions and asset hashes verified.")
            return
        summary = execute_publish_plan(plan, token=token, log=_echo_safe)
    except Exception as exc:  # noqa: BLE001
        raise click.ClickException(str(exc)) from exc
    _echo_safe(json.dumps(summary, ensure_ascii=False))


@main.command("types")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml.",
)
@click.option(
    "--out",
    "out_path",
    type=click.Path(file_okay=True, dir_okay=False, path_type=Path),
    default=None,
    help="Output .ts path (default: [ipc].types_out or src/generated/pywing.ts, relative to project root).",
)
@click.option(
    "--module",
    "extra_modules",
    multiple=True,
    help="Extra importable Python module containing @command handlers (repeatable).",
)
@click.option(
    "--check",
    "check_only",
    is_flag=True,
    help="Check that the generated file is up to date without writing it (for CI).",
)
@click.option(
    "--stdout",
    "print_stdout",
    is_flag=True,
    help="Print generated TypeScript to stdout instead of writing a file.",
)
def types_cmd(
    project_path: Path | None,
    out_path: Path | None,
    extra_modules: tuple[str, ...],
    check_only: bool,
    print_stdout: bool,
) -> None:
    """Generate typed TS clients and types from Python @command functions."""

    from pywing.ipc_codegen import (
        _project_types_out,
        run_codegen_subprocess,
        write_types_file,
    )
    from pywing.typed_ipc import TypedIpcError

    project = _load_project_or_die(project_path)
    target = (
        (out_path if out_path.is_absolute() else (project.root / out_path))
        if out_path is not None
        else _project_types_out(project.root)
    )
    try:
        payload = run_codegen_subprocess(project.root, project.entry, extra_modules)
    except TypedIpcError as exc:
        raise click.ClickException(str(exc)) from exc
    code = payload["code"]

    if print_stdout:
        click.echo(code, nl=False)
        return

    if check_only:
        existing = (
            target.read_text(encoding="utf-8").replace("\r\n", "\n")
            if target.is_file()
            else None
        )
        if existing != code:
            raise click.ClickException(
                f"{target} is out of date; run `pyw types` to regenerate"
            )
        _echo_safe(f"Types up to date: {target} ({payload['commands']} commands)")
        return

    write_types_file(target, code)
    event_note = f", {payload['events']} events" if payload.get("events") else ""
    _echo_safe(
        f"Generated {target} ({payload['commands']} commands, {payload['types']} model types{event_note})"
    )


@main.command("doctor")
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml (default: walk up from cwd).",
)
@click.option("--json", "as_json", is_flag=True, help="Print machine-readable JSON.")
def doctor_cmd(project_path: Path | None, as_json: bool) -> None:
    """Diagnose the environment, project configuration, and build readiness.

    Checks are read-only and include concrete remediation for blocking problems.
    Paths in the home directory and common secret values are redacted.
    """
    from pywing.doctor import doctor_exit_code, format_report, run_doctor, summarize

    results = run_doctor(project_path)
    exit_code = doctor_exit_code(results)
    if as_json:
        payload = {
            "schema_version": 1,
            "platform": sys.platform,
            "checks": [item.to_dict() for item in results],
            "summary": summarize(results),
            "ok": exit_code == 0,
        }
        click.echo(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        _echo_safe(format_report(results))
    if exit_code:
        raise SystemExit(exit_code)


@main.command("init")
@click.option(
    "--name",
    "app_name",
    default=None,
    help="App name for pywing.toml / package.json (default: current directory name).",
)
@click.option(
    "--ts/--js",
    "use_ts",
    default=True,
    show_default=True,
    help="Frontend template language: TypeScript with typed IPC (default) or JavaScript.",
)
def init_cmd(app_name: str | None, use_ts: bool) -> None:
    """Scaffold a pywing app into the current directory (Vite + src-pywing).

    Drops package.json, Vite config, src/, src-pywing/, and pywing.toml into
    cwd (Django-style). Frontend defaults to strict TypeScript (`--ts`); pass
    `--js` for plain JavaScript. Refuses if conflicting files already exist;
    .gitignore is merged. Use `pyw new <name>` to create a subdirectory instead.
    """
    root = Path.cwd().resolve()
    slug = _normalize_app_name(app_name if app_name is not None else root.name)
    title = (app_name.strip() if app_name else None) or root.name

    conflicts = _find_scaffold_conflicts(root, use_ts=use_ts)
    if conflicts:
        listed = ", ".join(conflicts)
        raise click.ClickException(
            f"refusing to scaffold into {root}: already has {listed}. "
            "Remove the conflicting paths, or use `pyw new <name>` to create "
            "a subdirectory."
        )

    _scaffold_into(root, name=slug, title=title, use_ts=use_ts)
    _echo_scaffold_next_steps(root, use_ts=use_ts)


def _echo_skills_list() -> None:
    from pywing import __version__
    from pywing.skills import list_skills

    click.echo(
        f"pywing {__version__} guides for agents. Print one with: pyw skills get <name>"
    )
    for skill in list_skills():
        click.echo("")
        click.echo(skill.name)
        click.echo(f"  {skill.description}")


@main.group(name="skills", invoke_without_command=True)
@click.pass_context
def skills_group(ctx: click.Context) -> None:
    """List agent guides bundled with this pywing version, or install the skill stub."""
    if ctx.invoked_subcommand is None:
        _echo_skills_list()


@skills_group.command("list")
def skills_list_cmd() -> None:
    """List available guides and when to use each."""
    _echo_skills_list()


@skills_group.command("get")
@click.argument("name")
def skills_get_cmd(name: str) -> None:
    """Print the full guide text for NAME (e.g. development, testing)."""
    from pywing.skills import get_skill, list_skills

    try:
        skill = get_skill(name)
    except KeyError as exc:
        names = ", ".join(s.name for s in list_skills())
        raise click.ClickException(
            f"no guide {name!r}: available guides are {names or '(none)'}"
        ) from exc
    click.echo(skill.text, nl=False)


@skills_group.command("install")
@click.argument(
    "path",
    required=False,
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=".",
)
def skills_install_cmd(path: Path) -> None:
    """Install or update the pywing-skills stub in PATH (.agents and .claude)."""
    from pywing.skills import install_skills

    target = path.resolve()
    try:
        written = install_skills(target)
    except OSError as exc:
        raise click.ClickException(f"cannot install skills in {target}: {exc}") from exc
    click.echo(f"Installed pywing-skills in {target}")
    for dest in written:
        click.echo(f"  {dest.relative_to(target).as_posix()}")


def _auto_options(func=None, *, settle: bool = False):
    def wrap(f):
        f = click.option(
            "--session",
            default="default",
            show_default=True,
            help="Session name remembering target instance/window.",
        )(f)
        f = click.option(
            "--window",
            default=None,
            help="Window id (int) or label; defaults to session window or primary.",
        )(f)
        f = click.option(
            "--pid",
            type=int,
            default=None,
            help="PID of the target running automation instance.",
        )(f)
        if settle:
            f = click.option(
                "--settle",
                is_flag=True,
                default=False,
                help="Wait for DOM quiet and print diff since last snapshot/diff.",
            )(f)
            f = click.option(
                "--timeout",
                default="15s",
                show_default=True,
                help="Request timeout (e.g. 500ms, 15s, 20).",
            )(f)
        return f

    return wrap(func) if func is not None else wrap


def _auto_timeout(timeout_text: str | None, *, default: str = "15s") -> tuple[float, int]:
    from pywing.automation_client import parse_duration_seconds

    seconds = parse_duration_seconds(timeout_text or default)
    settle_ms = max(500, min(12000, int(seconds * 1000) - 1500))
    return seconds, settle_ms


def _auto_target(pid: int | None, window: str | None, session: str):
    from pywing.automation_client import load_session, resolve_instance

    inst = resolve_instance(pid=pid, session=session)
    window_ref: Any = window
    if window is not None and isinstance(window, str) and window.strip().lstrip("-").isdigit():
        window_ref = int(window.strip())
    elif window is None:
        sess = load_session(session)
        if sess.get("pid") == inst.get("pid") and sess.get("window") is not None:
            window_ref = sess["window"]
    return inst, window_ref


def _auto_handle_errors(fn):
    from functools import wraps

    from pywing.automation_client import AutomationClientError

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (AutomationClientError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc

    return wrapper


@main.group(name="automation")
def automation_group() -> None:
    """Inspect and drive running pywing apps (enabled by default under pyw dev)."""


@automation_group.command("list")
@click.option("--json", "as_json", is_flag=True, help="Print instances as JSON.")
@_auto_handle_errors
def automation_list_cmd(as_json: bool) -> None:
    """List running pywing instances with automation enabled."""
    from pywing.automation_client import format_started, list_instances

    instances = list_instances()
    if as_json:
        click.echo(json.dumps(instances, indent=2, ensure_ascii=False, default=str))
        return
    if not instances:
        click.echo("No running pywing automation instances found.")
        return
    for inst in instances:
        started = format_started(inst.get("started"))
        started_part = f" started={started}" if started else ""
        click.echo(
            f"pid={inst['pid']} port={inst['port']} "
            f"{json.dumps(inst.get('title') or '', ensure_ascii=False)} "
            f"windows={len(inst.get('windows') or [])}{started_part} cwd={inst.get('cwd') or ''}"
        )


@automation_group.command("open")
@click.option("--json", "as_json", is_flag=True, help="Print session selection as JSON.")
@_auto_options
@_auto_handle_errors
def automation_open_cmd(
    pid: int | None, window: str | None, session: str, as_json: bool
) -> None:
    """Attach SESSION to a running instance (and optionally a default window)."""
    from pywing.automation_client import (
        load_session,
        resolve_instance,
        resolve_window_ref,
        save_session,
        send_request,
    )

    inst = resolve_instance(pid=pid, session=session)
    windows = list(inst.get("windows") or [])
    if not windows:
        windows = list(send_request(inst, "windows", {}, timeout=5.0) or [])
    window_id: int | None
    if window is not None:
        window_id = resolve_window_ref(windows, window)
    else:
        prev = load_session(session)
        prev_win = prev.get("window") if prev.get("pid") == inst.get("pid") else None
        window_id = (
            resolve_window_ref(windows, prev_win)
            if windows
            else None
        )
    save_session(
        session,
        {"pid": int(inst["pid"]), "window": window_id, "port": int(inst["port"])},
    )
    selected = {"pid": int(inst["pid"]), "window": window_id, "session": session, "windows": windows}
    if as_json:
        click.echo(json.dumps(selected, indent=2, ensure_ascii=False))
        return
    click.echo(f"Session '{session}' attached to pid {inst['pid']} (window={window_id}).")
    click.echo(format_windows_text_safe(windows, current=window_id))


def format_windows_text_safe(windows: list[dict[str, Any]], current: int | None = None) -> str:
    from pywing.automation_client import format_windows_text

    return format_windows_text(windows, current=current)


@automation_group.command("windows")
@click.option("--json", "as_json", is_flag=True, help="Print windows as JSON.")
@_auto_options
@_auto_handle_errors
def automation_windows_cmd(
    pid: int | None, window: str | None, session: str, as_json: bool
) -> None:
    """List windows of the target running app."""
    from pywing.automation_client import load_session, resolve_instance, send_request

    inst = resolve_instance(pid=pid, session=session)
    windows = list(send_request(inst, "windows", {}, timeout=5.0) or [])
    sess = load_session(session)
    current = sess.get("window") if sess.get("pid") == inst.get("pid") else None
    if as_json:
        click.echo(json.dumps(windows, indent=2, ensure_ascii=False))
        return
    click.echo(format_windows_text_safe(windows, current=current))


@automation_group.command("snapshot")
@click.option("-i", "--interactive", is_flag=True, help="Only show interactive controls.")
@click.option("--full", is_flag=True, help="Include extra fields (id, bounds).")
@click.option("--json", "as_json", is_flag=True, help="Print snapshot as JSON.")
@_auto_options
@_auto_handle_errors
def automation_snapshot_cmd(
    interactive: bool,
    full: bool,
    as_json: bool,
    pid: int | None,
    window: str | None,
    session: str,
) -> None:
    """Print a ref-tagged snapshot of a window's DOM (baseline for later diffs)."""
    from pywing.automation_client import send_request

    inst, window_ref = _auto_target(pid, window, session)
    result = send_request(
        inst,
        "snapshot",
        {
            "window": window_ref,
            "interactive": interactive,
            "full": full,
            "session": session,
            "timeout": 15.0,
        },
        timeout=20.0,
    )
    if as_json:
        click.echo(json.dumps(result, indent=2, ensure_ascii=False))
        return
    text = str(result.get("text") or "")
    click.echo(text if text else "(no visible elements)")


def _auto_action_params(
    pid: int | None,
    window: str | None,
    session: str,
    timeout_text: str,
    *,
    settle: bool,
) -> tuple[dict[str, Any], dict[str, Any], float]:
    inst, window_ref = _auto_target(pid, window, session)
    timeout_s, settle_ms = _auto_timeout(timeout_text)
    params: dict[str, Any] = {
        "window": window_ref,
        "session": session,
        "settle": settle,
        "timeout": timeout_s,
        "settle_timeout_ms": settle_ms,
    }
    return inst, params, timeout_s


def _echo_auto_action_result(result: dict[str, Any], *, settle: bool, show_value: bool = False) -> None:
    if show_value and "result" in result:
        click.echo(json.dumps(result.get("result"), ensure_ascii=False))
        if not settle:
            return
    if settle:
        diff = str(result.get("diff") or "")
        click.echo(diff if diff else "(no visible changes)")
    else:
        click.echo("ok")


@automation_group.command("click")
@click.argument("selector")
@_auto_options(settle=True)
@_auto_handle_errors
def automation_click_cmd(
    selector: str,
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Click an element by @ref, key=<key>, or CSS selector."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["selector"] = selector
    result = send_request(inst, "click", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle)


@automation_group.command("press")
@click.argument("selector")
@_auto_options(settle=True)
@_auto_handle_errors
def automation_press_cmd(
    selector: str,
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Press/activate a control (button click, checkbox toggle) by ref or selector."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["selector"] = selector
    result = send_request(inst, "press", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle)


@automation_group.command("fill")
@click.argument("selector")
@click.argument("text", nargs=-1, required=True)
@_auto_options(settle=True)
@_auto_handle_errors
def automation_fill_cmd(
    selector: str,
    text: tuple[str, ...],
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Replace the text of a field (input, textarea, select, contenteditable)."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["selector"] = selector
    params["value"] = text[0] if len(text) == 1 else " ".join(text)
    result = send_request(inst, "fill", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle)


@automation_group.command("key")
@click.argument("keys", nargs=-1, required=True)
@click.option("--selector", default=None, help="Optional ref/selector to focus before pressing keys.")
@_auto_options(settle=True)
@_auto_handle_errors
def automation_key_cmd(
    keys: tuple[str, ...],
    selector: str | None,
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Press keyboard keys (Enter, Tab, Escape, Shift+Tab, CmdOrCtrl+A, ...)."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["keys"] = list(keys)
    if selector:
        params["selector"] = selector
    result = send_request(inst, "key", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle)


@automation_group.command("type")
@click.argument("text", nargs=-1, required=True)
@_auto_options(settle=True)
@_auto_handle_errors
def automation_type_cmd(
    text: tuple[str, ...],
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Type text into the currently focused element."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["text"] = text[0] if len(text) == 1 else " ".join(text)
    result = send_request(inst, "type", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle)


@automation_group.command("text")
@click.argument("selector")
@_auto_options
@_auto_handle_errors
def automation_text_cmd(
    selector: str,
    pid: int | None,
    window: str | None,
    session: str,
) -> None:
    """Print the text (or input value) of an element matching SELECTOR."""
    from pywing.automation_client import send_request

    inst, window_ref = _auto_target(pid, window, session)
    result = send_request(
        inst,
        "text",
        {"selector": selector, "window": window_ref, "session": session},
        timeout=20.0,
    )
    click.echo(str(result.get("value") or ""))


@automation_group.command("eval")
@click.argument("expr", nargs=-1, required=True)
@_auto_options(settle=True)
@_auto_handle_errors
def automation_eval_cmd(
    expr: tuple[str, ...],
    pid: int | None,
    window: str | None,
    session: str,
    settle: bool,
    timeout: str,
) -> None:
    """Evaluate a JavaScript expression in the window and print its JSON result."""
    from pywing.automation_client import send_request

    inst, params, timeout_s = _auto_action_params(pid, window, session, timeout, settle=settle)
    params["expr"] = expr[0] if len(expr) == 1 else " ".join(expr)
    result = send_request(inst, "eval", params, timeout=timeout_s + 5.0)
    _echo_auto_action_result(result, settle=settle, show_value=True)


@automation_group.command("screenshot")
@click.argument("out", type=click.Path(dir_okay=False, path_type=Path))
@click.option(
    "--timeout",
    default="15s",
    show_default=True,
    help="Request timeout (e.g. 5s, 10000ms, 20).",
)
@_auto_options
@_auto_handle_errors
def automation_screenshot_cmd(
    out: Path,
    pid: int | None,
    window: str | None,
    session: str,
    timeout: str,
) -> None:
    """Save a PNG screenshot of a window's webview (currently Windows only)."""
    from pywing.automation_client import send_request

    inst, window_ref = _auto_target(pid, window, session)
    timeout_s, _ = _auto_timeout(timeout)
    result = send_request(
        inst,
        "screenshot",
        {
            "path": str(out.resolve()),
            "window": window_ref,
            "timeout": timeout_s,
        },
        timeout=timeout_s + 5.0,
    )
    click.echo(f"{result.get('path')} ({result.get('size')} bytes)")


@automation_group.command("close")
@click.option("--session", default="default", show_default=True)
@_auto_handle_errors
def automation_close_cmd(session: str) -> None:
    """Detach SESSION from its instance (the app keeps running)."""
    from pywing.automation_client import clear_session

    removed = clear_session(session)
    click.echo(
        f"Session '{session}' closed (app keeps running)."
        if removed
        else f"Session '{session}' was not attached."
    )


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


_PLUGIN_GUIDE_URL = "https://github.com/r1cardohj/pywing/blob/master/docs/api.md"

_PLUGIN_TEMPLATE = '''"""Local pywing plugin: __NAME__.

Guide: __GUIDE__
"""

from __future__ import annotations

from typing import Any

from pywing.plugins.base import Plugin, PluginContext


class __CLASS__(Plugin):
    name = "__NAME__"

    def commands(self) -> dict[str, Any]:
        return {"ping": self.ping}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def ping(self, value: str = "") -> str:
        """Example command; call from JS via pywing.invoke()."""
        return f"pong:{value}" if value else "pong"


def create() -> Plugin:
    """Factory registered in pywing.toml under [plugins.__NAME__]."""
    return __CLASS__()
'''

_PLUGIN_JS_TEMPLATE = '''// Frontend wrapper for the "__NAME__" pywing plugin.
// Guide: __GUIDE__
// Import from your frontend, for example:
//   import { ping } from "./plugins/__NAME__.js";

/**
 * Example command exposed by the __NAME__ plugin.
 * Equivalent to window.pywing.plugin("__NAME__").ping({ value }).
 * @param {string} [value]
 * @returns {Promise<string>}
 */
export async function ping(value = "") {
  return window.pywing.invoke("plugin:__NAME__|ping", { value });
}
'''

_PLUGIN_TS_TEMPLATE = '''// Frontend wrapper for the "__NAME__" pywing plugin.
// Guide: __GUIDE__
// Import from your frontend, for example:
//   import { ping } from "./plugins/__NAME__";
import { invoke } from "@pywing/api";

/**
 * Example command exposed by the __NAME__ plugin.
 * Equivalent to window.pywing.plugin("__NAME__").ping({ value }).
 */
export function ping(value: string = ""): Promise<string> {
  return invoke<string>("plugin:__NAME__|ping", { value });
}
'''

_PLUGINS_README_TEMPLATE = """# Local pywing plugins

This directory contains app-local Python plugins created with `pyw plugin new`.
Each module has a `create()` factory and is registered in `pywing.toml`:

```toml
[plugins.my_tool]
factory = "plugins.my_tool:create"
```

Frontend wrappers live in the app's frontend `plugins/` directory (for example
`src/plugins/`). Publishable plugin packages are generated with
`pyw plugin new <name> --package`.

Full guide: __GUIDE__
"""


@plugin.command("new")
@click.argument("name")
@click.option(
    "--ts/--js",
    "use_ts",
    default=None,
    help="Generate a TypeScript or JavaScript wrapper for app-local plugins "
    "(default: TypeScript when tsconfig.json exists).",
)
@click.option(
    "--package",
    "as_package",
    is_flag=True,
    help="Create a standalone, pip-installable plugin package.",
)
@click.option(
    "--path",
    "project_path",
    type=click.Path(file_okay=False, path_type=Path),
    default=None,
    help="App directory containing pywing.toml (local mode), or parent "
    "directory for --package (default: walk up from cwd / cwd).",
)
def plugin_new_cmd(
    name: str,
    project_path: Path | None,
    use_ts: bool | None,
    as_package: bool,
) -> None:
    """Scaffold a local app plugin or a distributable plugin package."""
    from pywing.plugins.config import BUILTIN_PLUGINS

    if as_package:
        from pywing.plugins.package_template import (
            normalize_package_input,
            render_plugin_package,
        )

        try:
            plugin_name, dist_name, module_name = normalize_package_input(name)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        if plugin_name in BUILTIN_PLUGINS:
            raise click.ClickException(
                f"{plugin_name!r} is a built-in plugin name; choose another name"
            )
        parent = project_path.resolve() if project_path else Path.cwd()
        target = (parent / dist_name).resolve()
        if target.exists():
            raise click.ClickException(f"already exists: {target}")
        files = render_plugin_package(name)
        for rel, content in files.items():
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        click.echo(f"Created plugin package {dist_name}")
        click.echo(f"  directory: {target}")
        click.echo(f"  backend:   {target / 'src' / module_name / '__init__.py'}")
        click.echo(f"  frontend:  {target / 'js'} (npm package)")
        click.echo(f"  readme:    {target / 'README.md'}")
        click.echo("Next:")
        click.echo(f"  cd {target.name}")
        click.echo("  uv pip install -e .    # or: python -m pip install -e .")
        click.echo("  cd js && npm install && npm run build")
        click.echo("  # add to your app's pywing.toml:")
        click.echo("  [plugins]")
        click.echo(f"  {plugin_name} = true")
        click.echo(f"  # in your app frontend: npm install {dist_name}")
        return

    project = _load_project_or_die(project_path)
    canonical = name.strip().lower().replace("-", "_")
    if (
        not canonical
        or not canonical.isascii()
        or not canonical[0].isalpha()
        or not all(ch.isalnum() or ch == "_" for ch in canonical)
    ):
        raise click.ClickException(
            f"invalid plugin name {name!r}: use letters, digits and underscores "
            "(hyphens are converted to underscores)"
        )
    if canonical in BUILTIN_PLUGINS:
        raise click.ClickException(
            f"{canonical!r} is a built-in plugin name; choose another name"
        )
    if canonical in project.plugins:
        raise click.ClickException(
            f"plugin {canonical!r} is already configured in {project.root / 'pywing.toml'}"
        )

    plugins_dir = project.entry.parent / "plugins"
    module_path = plugins_dir / f"{canonical}.py"
    if use_ts is None:
        use_ts = (project.root / "tsconfig.json").is_file()
    wrapper_ext = ".ts" if use_ts else ".js"
    wrapper_path = project.frontend_dir / "plugins" / f"{canonical}{wrapper_ext}"
    for existing in (
        project.frontend_dir / "plugins" / f"{canonical}.js",
        project.frontend_dir / "plugins" / f"{canonical}.ts",
    ):
        if existing.exists():
            raise click.ClickException(f"plugin frontend module already exists: {existing}")
    if module_path.exists():
        raise click.ClickException(f"plugin module already exists: {module_path}")

    class_name = "".join(part.capitalize() for part in canonical.split("_") if part) + "Plugin"
    plugins_dir.mkdir(parents=True, exist_ok=True)
    init_path = plugins_dir / "__init__.py"
    if not init_path.exists():
        init_path.write_text('"""Local pywing plugins."""\n', encoding="utf-8")
    plugins_readme = plugins_dir / "README.md"
    if not plugins_readme.exists():
        plugins_readme.write_text(
            _PLUGINS_README_TEMPLATE.replace("__GUIDE__", _PLUGIN_GUIDE_URL),
            encoding="utf-8",
        )
    module_path.write_text(
        _PLUGIN_TEMPLATE.replace("__NAME__", canonical)
        .replace("__CLASS__", class_name)
        .replace("__GUIDE__", _PLUGIN_GUIDE_URL),
        encoding="utf-8",
    )
    wrapper_path.parent.mkdir(parents=True, exist_ok=True)
    if use_ts:
        wrapper_path.write_text(
            _PLUGIN_TS_TEMPLATE.replace("__NAME__", canonical).replace(
                "__GUIDE__", _PLUGIN_GUIDE_URL
            ),
            encoding="utf-8",
        )
    else:
        wrapper_path.write_text(
            _PLUGIN_JS_TEMPLATE.replace("__NAME__", canonical).replace(
                "__GUIDE__", _PLUGIN_GUIDE_URL
            ),
            encoding="utf-8",
        )

    toml_path = project.root / "pywing.toml"
    existing = toml_path.read_text(encoding="utf-8")
    separator = "" if existing.endswith("\n") else "\n"
    addition = (
        f"{separator}\n[plugins.{canonical}]\n"
        f'factory = "plugins.{canonical}:create"\n'
    )
    toml_path.write_text(existing + addition, encoding="utf-8")

    click.echo(f"Created plugin {canonical}")
    click.echo(f"  backend:  {module_path}")
    click.echo(f"  frontend: {wrapper_path}")
    click.echo(f"  config:   {toml_path} [plugins.{canonical}]")
    click.echo("Next:")
    click.echo("  pyw plugin list")
    import_spec = (
        f"./plugins/{canonical}" if use_ts else f"./plugins/{canonical}.js"
    )
    click.echo(f'  import {{ ping }} from "{import_spec}"; await ping("hi")')
    click.echo(
        f'  or: await pywing.plugin("{canonical}").ping({{ value: "hi" }})'
    )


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
