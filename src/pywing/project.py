from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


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
    dev_host: str
    dev_port: int
    build_mode: str
    output_dir: Path
    before_dev_command: str
    before_build_command: str
    plugins: dict[str, Any] = field(default_factory=dict)

    @property
    def dev_url(self) -> str:
        return f"http://{self.dev_host}:{self.dev_port}"

    @property
    def ui_dir(self) -> Path | None:
        """Static assets to bundle. Prefer Vite build output, else legacy folders."""
        if self.frontend_dist.is_dir() and (self.frontend_dist / "index.html").is_file():
            return self.frontend_dist
        if self.frontend_dir.is_dir():
            return self.frontend_dir
        legacy = self.root / "ui"
        return legacy if legacy.is_dir() else None

    @property
    def has_vite(self) -> bool:
        return (self.root / "vite.config.js").is_file() or (
            self.root / "vite.config.ts"
        ).is_file() or (self.root / "package.json").is_file()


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

    frontend_rel = str(build.get("frontend_dir") or app.get("frontend_dir") or "src")
    frontend_dir = (project_root / frontend_rel).resolve()
    frontend_dist = (
        project_root / str(build.get("frontend_dist") or "dist-frontend")
    ).resolve()

    host, port = _parse_dev_url(str(build.get("dev_url") or "http://127.0.0.1:5173"))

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
        dev_host=host,
        dev_port=port,
        build_mode=mode,
        output_dir=(project_root / str(build.get("output") or "dist")).resolve(),
        before_dev_command=str(build.get("before_dev_command") or "npm run dev"),
        before_build_command=str(build.get("before_build_command") or "npm run build"),
        plugins=dict(plugins),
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
        return (
            (path / "dist-frontend").is_dir()
            or (path / "pywing.toml").is_file()
            or (path / "ui").is_dir()
            or ((path / "src").is_dir() and (path / "package.json").is_file())
        )

    # Packaged / flat: assets sit beside the entry script.
    if _looks_like_root(here):
        return here
    if _looks_like_root(here.parent):
        return here.parent
    return here
