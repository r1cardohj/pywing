from __future__ import annotations

import os
import string
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_FRONTEND_DIR = "src"
DEFAULT_FRONTEND_DIST = "dist-frontend"
ARTIFACT_NAME_FIELDS = frozenset({"name", "version", "platform", "arch", "format"})


@dataclass(frozen=True)
class ExtraResource:
    """A file or directory copied into the bundle's resource directory."""

    source: Path
    destination: str


@dataclass(frozen=True)
class FastBuildOptions:
    """Options for ``pyw build --fast`` configured under ``[build]``."""

    include_packages: tuple[str, ...] = ()
    exclude_packages: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()
    hookspath: tuple[Path, ...] = ()
    runtime_hooks: tuple[Path, ...] = ()
    precompile: bool = True
    bytecode_only: bool = True
    prune_stdlib: bool = True
    prune_pywin32: bool = True
    include_stdlib: tuple[str, ...] = ()
    exclude_stdlib: tuple[str, ...] = ()
    icon: Path | None = None
    files: tuple[str, ...] = ()
    extra_resources: tuple[ExtraResource, ...] = ()
    after_pack: tuple[str, ...] = ()
    after_sign: tuple[str, ...] = ()
    artifact_name: str | None = None
    bundle: str = "dir"
    publisher: str | None = None
    sign: bool = True
    signing_identity: str | None = None
    hardened_runtime: bool | None = None
    entitlements: Path | None = None
    notarize: bool = False
    notarize_keychain_profile: str | None = None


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

# Bundle format: "dir", "app", "dmg", "zip", or "installer".
# "app" and "dmg" are macOS only, "installer" is Windows only; "dmg", "zip",
# and "installer" require --fast.
bundle = "dir"
# Company/publisher shown in Windows exe metadata and the installer.
# publisher = "Your Company"

# macOS code signing and notarization for app/dmg/zip bundles.
sign = true
# signing_identity = "Developer ID Application: Your Name (TEAMID)"
# hardened_runtime defaults to true for named identities, false for ad-hoc.
# entitlements = "build/entitlements.plist"
notarize = false
# notarize_keychain_profile = "pywing-notary"

# Ship bytecode only (sibling .pyc files, no .py sources) when precompiling.
bytecode_only = true

# Standard-library pruning for --fast (default on). Unused standard-library
# modules are removed based on a static import graph. If the app loads stdlib
# modules dynamically, list them under include_stdlib; exclude_stdlib forces
# modules out. Set prune_stdlib = false to keep the full standard library.
prune_stdlib = true
# include_stdlib = ["sqlite3", "email.parser"]
# exclude_stdlib = ["unittest", "turtle"]

# Prune unused pywin32 modules on Windows based on static import analysis.
prune_pywin32 = true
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


def _command_list(build: dict[str, Any], key: str) -> tuple[str, ...]:
    value = build.get(key)
    if value is None:
        return ()
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError(
                f"pywing.toml [build].{key} must be a non-empty string "
                "or a list of non-empty strings"
            )
        return (text,)
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ValueError(
            f"pywing.toml [build].{key} must be a non-empty string "
            "or a list of non-empty strings"
        )
    return tuple(item.strip() for item in value)


def _parse_file_patterns(build: dict[str, Any]) -> tuple[str, ...]:
    patterns: list[str] = []
    for raw in _build_string_list(build, "files"):
        negated = raw.startswith("!")
        pattern = raw[1:].strip() if negated else raw
        if not pattern:
            raise ValueError("pywing.toml [build].files patterns must not be empty")
        pattern = pattern.replace("\\", "/")
        while pattern.startswith("./"):
            pattern = pattern[2:]
        if pattern.startswith("/") or (
            len(pattern) >= 2 and pattern[1] == ":"
        ):
            raise ValueError(
                f"pywing.toml [build].files pattern must be relative: {raw!r}"
            )
        parts = [part for part in pattern.split("/") if part not in {"", "."}]
        if not parts or ".." in parts:
            raise ValueError(
                f"pywing.toml [build].files pattern is unsafe: {raw!r}"
            )
        patterns.append(("!" if negated else "") + "/".join(parts))
    return tuple(patterns)


def _normalize_extra_destination(raw: Any, label: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(
            f"pywing.toml {label}.destination must be a non-empty string"
        )
    destination = raw.strip().replace("\\", "/")
    while destination.startswith("./"):
        destination = destination[2:]
    destination = destination.rstrip("/")
    if (
        not destination
        or destination.startswith("/")
        or (len(destination) >= 2 and destination[1] == ":")
    ):
        raise ValueError(
            f"pywing.toml {label}.destination must be relative to the resource root"
        )
    parts = [part for part in destination.split("/") if part not in {"", "."}]
    if not parts or ".." in parts:
        raise ValueError(
            f"pywing.toml {label}.destination is unsafe: {raw!r}"
        )
    return "/".join(parts)


def _default_extra_destination(project_root: Path, source: Path) -> str:
    try:
        relative = source.relative_to(project_root)
    except ValueError:
        return source.name
    return relative.as_posix()


def _parse_extra_resources(
    project_root: Path, build: dict[str, Any]
) -> tuple[ExtraResource, ...]:
    value = build.get("extra_resources")
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError(
            "pywing.toml [build].extra_resources must be a list of paths or tables"
        )
    root = project_root.resolve()
    entries: list[ExtraResource] = []
    for index, item in enumerate(value):
        label = f"[build].extra_resources[{index}]"
        raw_destination: Any = None
        if isinstance(item, str):
            raw_source = item.strip()
            if not raw_source:
                raise ValueError(
                    f"pywing.toml {label} must be a non-empty path string"
                )
        elif isinstance(item, dict):
            unknown = sorted(set(item) - {"source", "destination"})
            if unknown:
                raise ValueError(
                    f"pywing.toml {label} has unknown key(s): "
                    + ", ".join(unknown)
                )
            raw_source_value = item.get("source")
            if not isinstance(raw_source_value, str) or not raw_source_value.strip():
                raise ValueError(
                    f"pywing.toml {label}.source must be a non-empty string"
                )
            raw_source = raw_source_value.strip()
            raw_destination = item.get("destination")
        else:
            raise ValueError(
                f"pywing.toml {label} must be a path string or a table with 'source'"
            )
        source_path = Path(raw_source).expanduser()
        source = (
            source_path if source_path.is_absolute() else root / source_path
        ).resolve()
        if source == root:
            raise ValueError(
                f"pywing.toml {label} source must not be the project root"
            )
        destination = (
            _default_extra_destination(root, source)
            if raw_destination is None
            else _normalize_extra_destination(raw_destination, label)
        )
        entries.append(ExtraResource(source=source, destination=destination))
    return tuple(entries)


def _parse_artifact_name(build: dict[str, Any]) -> str | None:
    raw = build.get("artifact_name")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(
            "pywing.toml [build].artifact_name must be a non-empty string"
        )
    template = raw.strip()
    if "/" in template or "\\" in template:
        raise ValueError(
            "pywing.toml [build].artifact_name must not contain path separators"
        )
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise ValueError(
            f"pywing.toml [build].artifact_name is invalid: {exc}"
        ) from exc
    for _literal, field_name, format_spec, conversion in parsed:
        if field_name is None:
            continue
        if field_name not in ARTIFACT_NAME_FIELDS:
            allowed = ", ".join(sorted(ARTIFACT_NAME_FIELDS))
            raise ValueError(
                "pywing.toml [build].artifact_name has unknown placeholder "
                f"{{{field_name}}}; allowed: {allowed}"
            )
        if format_spec or conversion:
            raise ValueError(
                "pywing.toml [build].artifact_name does not support "
                "format specs or conversions"
            )
    return template


def _parse_stdlib_modules(build: dict[str, Any], key: str) -> tuple[str, ...]:
    modules: list[str] = []
    for raw in _build_string_list(build, key):
        name = raw.strip()
        parts = name.split(".")
        if not name or any(not part.isidentifier() for part in parts):
            raise ValueError(
                f"pywing.toml [build].{key} entries must be dotted Python "
                f"module names, got {raw!r}"
            )
        modules.append(name)
    return tuple(modules)


def _parse_fast_options(project_root: Path, build: dict[str, Any]) -> FastBuildOptions:
    precompile = build.get("precompile", True)
    if not isinstance(precompile, bool):
        raise ValueError("pywing.toml [build].precompile must be a boolean")

    prune_stdlib = build.get("prune_stdlib", True)
    if not isinstance(prune_stdlib, bool):
        raise ValueError("pywing.toml [build].prune_stdlib must be a boolean")

    bytecode_only = build.get("bytecode_only", True)
    if not isinstance(bytecode_only, bool):
        raise ValueError("pywing.toml [build].bytecode_only must be a boolean")

    prune_pywin32 = build.get("prune_pywin32", True)
    if not isinstance(prune_pywin32, bool):
        raise ValueError("pywing.toml [build].prune_pywin32 must be a boolean")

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

    raw_bundle = build.get("bundle", "dir")
    if not isinstance(raw_bundle, str) or not raw_bundle.strip():
        raise ValueError("pywing.toml [build].bundle must be a non-empty string")
    bundle = raw_bundle.strip().lower()
    if bundle not in {"dir", "app", "dmg", "zip", "installer"}:
        raise ValueError(
            "pywing.toml [build].bundle must be one of: "
            "dir, app, dmg, zip, installer"
        )

    raw_publisher = build.get("publisher")
    if raw_publisher is None:
        publisher = None
    elif not isinstance(raw_publisher, str) or not raw_publisher.strip():
        raise ValueError(
            "pywing.toml [build].publisher must be a non-empty string"
        )
    else:
        publisher = raw_publisher.strip()

    sign = build.get("sign", True)
    if not isinstance(sign, bool):
        raise ValueError("pywing.toml [build].sign must be a boolean")

    raw_identity = build.get("signing_identity")
    if raw_identity is None:
        signing_identity = None
    elif not isinstance(raw_identity, str) or not raw_identity.strip():
        raise ValueError(
            "pywing.toml [build].signing_identity must be a non-empty string"
        )
    else:
        signing_identity = raw_identity.strip()

    hardened_runtime = build.get("hardened_runtime")
    if hardened_runtime is not None and not isinstance(hardened_runtime, bool):
        raise ValueError(
            "pywing.toml [build].hardened_runtime must be a boolean"
        )

    raw_entitlements = build.get("entitlements")
    if raw_entitlements is None:
        entitlements = None
    elif not isinstance(raw_entitlements, str) or not raw_entitlements.strip():
        raise ValueError(
            "pywing.toml [build].entitlements must be a non-empty string"
        )
    else:
        entitlements = (project_root / raw_entitlements.strip()).resolve()

    notarize = build.get("notarize", False)
    if not isinstance(notarize, bool):
        raise ValueError("pywing.toml [build].notarize must be a boolean")

    raw_notary_profile = build.get("notarize_keychain_profile")
    if raw_notary_profile is None:
        notarize_keychain_profile = None
    elif not isinstance(raw_notary_profile, str) or not raw_notary_profile.strip():
        raise ValueError(
            "pywing.toml [build].notarize_keychain_profile must be a non-empty string"
        )
    else:
        notarize_keychain_profile = raw_notary_profile.strip()

    return FastBuildOptions(
        include_packages=_build_string_list(build, "include_packages"),
        exclude_packages=_build_string_list(build, "exclude_packages"),
        extras=_build_string_list(build, "extras"),
        hookspath=_paths("hookspath"),
        runtime_hooks=_paths("runtime_hooks"),
        precompile=precompile,
        bytecode_only=bytecode_only,
        prune_stdlib=prune_stdlib,
        prune_pywin32=prune_pywin32,
        include_stdlib=_parse_stdlib_modules(build, "include_stdlib"),
        exclude_stdlib=_parse_stdlib_modules(build, "exclude_stdlib"),
        icon=icon,
        files=_parse_file_patterns(build),
        extra_resources=_parse_extra_resources(project_root, build),
        after_pack=_command_list(build, "after_pack"),
        after_sign=_command_list(build, "after_sign"),
        artifact_name=_parse_artifact_name(build),
        bundle=bundle,
        publisher=publisher,
        sign=sign,
        signing_identity=signing_identity,
        hardened_runtime=hardened_runtime,
        entitlements=entitlements,
        notarize=notarize,
        notarize_keychain_profile=notarize_keychain_profile,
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
    if (
        require_entry
        and not entry.is_file()
        and not entry.with_suffix(".pyc").is_file()
    ):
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


def resources_path() -> Path:
    """Directory holding packaged extra resources (project root in dev).

    Fast builds export ``PYWING_RESOURCES_DIR`` before runtime hooks and the app
    entry run. In development there is no packaged resource root, so the
    project root is returned (matching the default extra_resources layout).
    """
    override = os.environ.get("PYWING_RESOURCES_DIR")
    if override:
        return Path(override).expanduser().resolve()
    project = try_load_project()
    if project is not None:
        return project.root
    return Path.cwd().resolve()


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
