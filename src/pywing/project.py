from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_FRONTEND_DIR = "src"
DEFAULT_FRONTEND_DIST = "dist-frontend"


@dataclass(frozen=True)
class FastBuildOptions:
    """Options for ``pyw build --fast`` configured under ``[build]``."""

    include_packages: tuple[str, ...] = ()
    exclude_packages: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()
    hookspath: tuple[Path, ...] = ()
    runtime_hooks: tuple[Path, ...] = ()
    precompile: bool = True
    icon: Path | None = None


@dataclass(frozen=True)
class PywingProject:
    root: Path
    name: str
    entry: Path
    title: str
    width: int
    height: int
    url: str
    frontend_dir: Path
    frontend_dist: Path
    dev_url: str | None
    dev_host: str
    dev_port: int
    build_mode: str
    output_dir: Path
    before_dev_command: str
    before_build_command: str
    plugins: dict[str, Any] = field(default_factory=dict)
    fast_options: FastBuildOptions = field(default_factory=FastBuildOptions)
    bundle_id: str | None = None

    @property
    def uses_dev_server(self) -> bool:
        """Explicit frontend dev-server mode (``dev_url``/``before_dev_command``)."""
        return bool(self.dev_url or self.before_dev_command)

    @property
    def assets_ready(self) -> bool:
        return (self.frontend_dist / "index.html").is_file()


DEFAULT_TOML = """\
[app]
name = "{name}"
entry = "src-pywing/main.py"
title = "{title}"
width = 960
height = 640
url = "pywing://localhost/"

[build]
mode = "onefile"
output = "dist"
frontend_dir = "src"
frontend_dist = "dist-frontend"
dev_url = "http://127.0.0.1:5173"
before_dev_command = "npm run dev"
before_build_command = "npm run build"
"""


def find_project_root(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    for path in (cur, *cur.parents):
        if (path / "pywing.toml").is_file():
            return path
    return None


def _build_string_list(build: dict[str, Any], key: str) -> tuple[str, ...]:
    value = build.get(key)
    if value is None:
        return ()
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ValueError(
            f"pywing.toml [build].{key} must be a list of non-empty strings"
        )
    return tuple(item.strip() for item in value)


def _parse_fast_options(project_root: Path, build: dict[str, Any]) -> FastBuildOptions:
    precompile = build.get("precompile", True)
    if not isinstance(precompile, bool):
        raise ValueError("pywing.toml [build].precompile must be a boolean")

    def _paths(key: str) -> tuple[Path, ...]:
        return tuple(
            (project_root / raw).resolve()
            for raw in _build_string_list(build, key)
        )

    raw_icon = build.get("icon")
    if raw_icon is None:
        icon = None
    elif not isinstance(raw_icon, str) or not raw_icon.strip():
        raise ValueError("pywing.toml [build].icon must be a non-empty string")
    else:
        icon = (project_root / raw_icon.strip()).resolve()

    return FastBuildOptions(
        include_packages=_build_string_list(build, "include_packages"),
        exclude_packages=_build_string_list(build, "exclude_packages"),
        extras=_build_string_list(build, "extras"),
        hookspath=_paths("hookspath"),
        runtime_hooks=_paths("runtime_hooks"),
        precompile=precompile,
        icon=icon,
    )


def _parse_dev_url(raw: str) -> tuple[str, int]:
    text = raw.strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    host, _, port_s = text.partition(":")
    host = host or "127.0.0.1"
    try:
        port = int(port_s or "5173")
    except ValueError:
        port = 5173
    return host, port


def load_project(root: Path | None = None, *, require_entry: bool = True) -> PywingProject:
    project_root = root or find_project_root()
    if project_root is None:
        raise FileNotFoundError(
            "No pywing.toml found. Run inside a pywing app, or pass --path."
        )

    toml_path = project_root / "pywing.toml"
    if not toml_path.is_file():
        raise FileNotFoundError(
            f"No pywing.toml found in {project_root}. "
            "Run inside a pywing app, or pass --path."
        )

    data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    app = data.get("app") or {}
    build = data.get("build") or {}
    plugins = data.get("plugins") or {}
    if not isinstance(plugins, dict):
        raise ValueError("pywing.toml [plugins] must be a table")

    name = str(app.get("name") or project_root.name)
    entry_rel = str(app.get("entry") or "src-pywing/main.py")
    entry = (project_root / entry_rel).resolve()
    if require_entry and not entry.is_file():
        raise FileNotFoundError(f"entry not found: {entry}")

    mode = str(build.get("mode") or "onefile").lower()
    if mode not in {"onefile", "standalone"}:
        raise ValueError("build.mode must be 'onefile' or 'standalone'")

    frontend_rel = str(
        build.get("frontend_dir") or app.get("frontend_dir") or DEFAULT_FRONTEND_DIR
    )
    frontend_dir = (project_root / frontend_rel).resolve()
    frontend_dist = (
        project_root
        / str(build.get("frontend_dist") or DEFAULT_FRONTEND_DIST)
    ).resolve()

    raw_dev_url = build.get("dev_url") or app.get("dev_url")
    dev_url = str(raw_dev_url).strip().rstrip("/") if raw_dev_url else None
    if dev_url == "":
        dev_url = None
    host, port = (
        _parse_dev_url(dev_url) if dev_url is not None else ("127.0.0.1", 5173)
    )
    before_dev_command = str(build.get("before_dev_command") or "").strip()
    before_build_command = str(build.get("before_build_command") or "").strip()
    if before_dev_command and dev_url is None:
        raise ValueError(
            "pywing.toml [build] before_dev_command requires dev_url"
        )
    raw_bundle_id = app.get("bundle_id")
    if raw_bundle_id is None:
        bundle_id = None
    elif not isinstance(raw_bundle_id, str) or not raw_bundle_id.strip():
        raise ValueError("pywing.toml [app].bundle_id must be a non-empty string")
    else:
        bundle_id = raw_bundle_id.strip()

    return PywingProject(
        root=project_root,
        name=name,
        entry=entry,
        title=str(app.get("title") or name),
        width=int(app.get("width") or 960),
        height=int(app.get("height") or 640),
        url=str(app.get("url") or "pywing://localhost/"),
        frontend_dir=frontend_dir,
        frontend_dist=frontend_dist,
        dev_url=dev_url,
        dev_host=host,
        dev_port=port,
        build_mode=mode,
        output_dir=(project_root / str(build.get("output") or "dist")).resolve(),
        before_dev_command=before_dev_command,
        before_build_command=before_build_command,
        plugins=dict(plugins),
        fast_options=_parse_fast_options(project_root, build),
        bundle_id=bundle_id,
    )


def try_load_project(start: Path | None = None) -> PywingProject | None:
    """Best-effort project load for App defaults (entry may be missing when packaged)."""
    import os

    candidates: list[Path] = []
    if start is not None:
        resolved = start.resolve()
        if (resolved / "pywing.toml").is_file():
            candidates.append(resolved)
    env_root = os.environ.get("PYWING_PROJECT_ROOT")
    if env_root:
        candidates.append(Path(env_root).resolve())
    found = find_project_root(start)
    if found is not None:
        candidates.append(found)

    seen: set[Path] = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        try:
            return load_project(cand, require_entry=False)
        except (FileNotFoundError, ValueError, OSError, TypeError):
            continue
    return None


def is_windows() -> bool:
    return sys.platform == "win32"


def resolve_app_root(entry_file: Path) -> Path:
    """Project root from a backend entry (``src-pywing/main.py`` → parent).

    Also handles Nuitka onefile layouts where ``main.py`` is flattened next to
    bundled ``dist-frontend/``.
    """
    here = entry_file.resolve().parent
    if here.name in {"src-pywing", "src_pywing"}:
        return here.parent

    def _looks_like_root(path: Path) -> bool:
        # Packaged apps always ship pywing.toml; dist-frontend is the default
        # frontend_dist kept for flat layouts without config.
        return (path / "pywing.toml").is_file() or (
            path / DEFAULT_FRONTEND_DIST
        ).is_dir()

    # Packaged / flat: assets sit beside the entry script.
    if _looks_like_root(here):
        return here
    if _looks_like_root(here.parent):
        return here.parent
    return here
