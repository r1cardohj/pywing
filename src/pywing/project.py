from __future__ import annotations

import difflib
import os
import string
import sys
import tomllib
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_FRONTEND_DIR = "src"
DEFAULT_FRONTEND_DIST = "dist-frontend"
ARTIFACT_NAME_FIELDS = frozenset({"name", "version", "platform", "arch", "format"})
_BUNDLE_FORMATS = frozenset({"dir", "app", "dmg", "zip", "installer"})


class ConfigError(ValueError):
    """A pywing.toml validation error with location and remediation guidance."""

    def __init__(
        self,
        path: Path,
        key: str,
        message: str,
        *,
        hint: str | None = None,
    ) -> None:
        self.path = path
        self.key = key
        self.message = message
        self.hint = hint
        super().__init__(self._format())

    def _format(self) -> str:
        key = self.key
        if "." in key:
            section, _, rest = key.partition(".")
            formatted_key = f"[{section}].{rest}"
        else:
            formatted_key = f"[{key}]"
        text = f"{self.path}: {formatted_key} {self.message}"
        if self.hint:
            text += f"\n  hint: {self.hint}"
        return text


@dataclass(frozen=True)
class ExtraResource:
    """A file or directory copied into the bundle's resource directory."""

    source: Path
    destination: str


@dataclass(frozen=True)
class FastBuildOptions:
    """Options for ``pyw build`` packaging configured under ``[build]``."""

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
    output_dir: Path
    before_dev_command: str
    before_build_command: str
    plugins: dict[str, Any] = field(default_factory=dict)
    fast_options: FastBuildOptions = field(default_factory=FastBuildOptions)
    bundle_id: str | None = None
    remote_origins: tuple[str, ...] = ()
    ui: str = "web"
    material: str | None = None

    @property
    def is_native_ui(self) -> bool:
        return self.ui == "native"

    @property
    def uses_dev_server(self) -> bool:
        """Explicit frontend dev-server mode (``dev_url``/``before_dev_command``)."""
        return not self.is_native_ui and bool(self.dev_url or self.before_dev_command)

    @property
    def assets_ready(self) -> bool:
        return self.is_native_ui or (self.frontend_dist / "index.html").is_file()


DEFAULT_TOML = """\
[app]
name = "{name}"
entry = "src-pywing/main.py"
title = "{title}"
width = 960
height = 640
url = "pywing://localhost/"

# Remote pages are denied unless listed. A listed origin is trusted like the
# app frontend and can call every registered Python command.
# [security]
# remote_origins = ["https://app.example.com"]

[build]
output = "dist"
frontend_dir = "src"
frontend_dist = "dist-frontend"
dev_url = "http://127.0.0.1:5173"
before_dev_command = "npm run dev"
before_build_command = "npm run build"

# Bundle format: "dir", "app", "dmg", "zip", or "installer".
# "app" and "dmg" are macOS only; "zip" is macOS/Windows; "installer" is
# Windows only.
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

# Standard-library pruning (default on). Unused standard-library modules are
# removed based on a static import graph. If the app loads stdlib modules
# dynamically, list them under include_stdlib; exclude_stdlib forces modules
# out. Set prune_stdlib = false to keep the full standard library.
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


def _type_name(value: Any) -> str:
    return type(value).__name__


def _require_str(
    value: Any,
    path: Path,
    key: str,
    *,
    allow_empty: bool = False,
    default: str | None = None,
) -> str:
    if value is None:
        if default is None:
            raise ConfigError(path, key, "must be a non-empty string, got None")
        return default
    if not isinstance(value, str):
        raise ConfigError(
            path,
            key,
            f"must be a non-empty string, got {_type_name(value)}",
            hint="Use a quoted TOML string, e.g. \"value\".",
        )
    text = value.strip()
    if not allow_empty and not text:
        raise ConfigError(
            path,
            key,
            "must be a non-empty string",
            hint="Remove the field or provide a non-empty value.",
        )
    return text


def _require_bool(value: Any, path: Path, key: str, *, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(
            path,
            key,
            f"must be a boolean, got {_type_name(value)}",
            hint="Use true or false (without quotes).",
        )
    return value


def _require_int(
    value: Any,
    path: Path,
    key: str,
    *,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(
            path,
            key,
            f"must be an integer, got {_type_name(value)}",
            hint="Use a whole number without quotes, e.g. 960.",
        )
    if minimum is not None and value < minimum:
        raise ConfigError(
            path,
            key,
            f"must be at least {minimum}, got {value}",
            hint=f"Choose a value between {minimum} and {maximum or 'unlimited'}.",
        )
    if maximum is not None and value > maximum:
        raise ConfigError(
            path,
            key,
            f"must be at most {maximum}, got {value}",
            hint=f"Choose a value between {minimum or 0} and {maximum}.",
        )
    return value


def _warn_unknown_fields(
    table: dict[str, Any],
    allowed: set[str],
    section: str,
    path: Path,
) -> None:
    for field_name in sorted(set(table) - allowed):
        suggestion = difflib.get_close_matches(field_name, allowed, n=1)
        hint = f' did you mean "{suggestion[0]}"?' if suggestion else ""
        warnings.warn(
            f'{path}: [{section}] unknown field "{field_name}";{hint}',
            UserWarning,
            stacklevel=3,
        )


def _build_string_list(
    build: dict[str, Any], key: str, path: Path
) -> tuple[str, ...]:
    value = build.get(key)
    if value is None:
        return ()
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ConfigError(
            path,
            f"build.{key}",
            "must be a list of non-empty strings",
            hint='Example: ["package-one", "package-two"].',
        )
    return tuple(item.strip() for item in value)


def _command_list(
    build: dict[str, Any], key: str, path: Path
) -> tuple[str, ...]:
    value = build.get(key)
    if value is None:
        return ()
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ConfigError(
                path,
                f"build.{key}",
                "must be a non-empty string or a list of non-empty strings",
                hint='Example: "npm run postbuild" or ["cmd1", "cmd2"].',
            )
        return (text,)
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ConfigError(
            path,
            f"build.{key}",
            "must be a non-empty string or a list of non-empty strings",
            hint='Example: "npm run postbuild" or ["cmd1", "cmd2"].',
        )
    return tuple(item.strip() for item in value)


def _parse_file_patterns(build: dict[str, Any], path: Path) -> tuple[str, ...]:
    patterns: list[str] = []
    for raw in _build_string_list(build, "files", path):
        negated = raw.startswith("!")
        pattern = raw[1:].strip() if negated else raw
        if not pattern:
            raise ConfigError(
                path,
                "build.files",
                "patterns must not be empty",
                hint='Use relative glob patterns such as "src-pywing/**".',
            )
        pattern = pattern.replace("\\", "/")
        while pattern.startswith("./"):
            pattern = pattern[2:]
        if pattern.startswith("/") or (
            len(pattern) >= 2 and pattern[1] == ":"
        ):
            raise ConfigError(
                path,
                "build.files",
                f"pattern must be relative: {raw!r}",
                hint="Remove the leading drive letter or slash.",
            )
        parts = [part for part in pattern.split("/") if part not in {"", "."}]
        if not parts or ".." in parts:
            raise ConfigError(
                path,
                "build.files",
                f"pattern is unsafe: {raw!r}",
                hint='Avoid ".." and empty path segments.',
            )
        patterns.append(("!" if negated else "") + "/".join(parts))
    return tuple(patterns)


def _normalize_extra_destination(raw: Any, label: str, path: Path) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(
            path,
            label,
            "destination must be a non-empty string",
            hint='Example: destination = "assets".',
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
        raise ConfigError(
            path,
            label,
            "destination must be relative to the resource root",
            hint="Remove the leading drive letter or slash.",
        )
    parts = [part for part in destination.split("/") if part not in {"", "."}]
    if not parts or ".." in parts:
        raise ConfigError(
            path,
            label,
            f"destination is unsafe: {raw!r}",
            hint='Avoid ".." and empty path segments.',
        )
    return "/".join(parts)


def _default_extra_destination(project_root: Path, source: Path) -> str:
    try:
        relative = source.relative_to(project_root)
    except ValueError:
        return source.name
    return relative.as_posix()


def _parse_extra_resources(
    project_root: Path, build: dict[str, Any], path: Path
) -> tuple[ExtraResource, ...]:
    value = build.get("extra_resources")
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ConfigError(
            path,
            "build.extra_resources",
            "must be a list of paths or tables",
            hint='Example: ["assets", {source = "config.json", destination = "config.json"}].',
        )
    root = project_root.resolve()
    entries: list[ExtraResource] = []
    for index, item in enumerate(value):
        label = f"build.extra_resources[{index}]"
        raw_destination: Any = None
        if isinstance(item, str):
            raw_source = item.strip()
            if not raw_source:
                raise ConfigError(
                    path,
                    label,
                    "must be a non-empty path string",
                    hint='Use a relative path such as "assets".',
                )
        elif isinstance(item, dict):
            unknown = sorted(set(item) - {"source", "destination"})
            if unknown:
                raise ConfigError(
                    path,
                    label,
                    "has unknown key(s): " + ", ".join(unknown),
                    hint="Only source and destination are supported.",
                )
            raw_source_value = item.get("source")
            if not isinstance(raw_source_value, str) or not raw_source_value.strip():
                raise ConfigError(
                    path,
                    f"{label}.source",
                    "must be a non-empty string",
                    hint='Example: source = "assets".',
                )
            raw_source = raw_source_value.strip()
            raw_destination = item.get("destination")
        else:
            raise ConfigError(
                path,
                label,
                "must be a path string or a table with 'source'",
                hint='Use "assets" or {source = "assets", destination = "assets"}.',
            )
        source_path = Path(raw_source).expanduser()
        source = (
            source_path if source_path.is_absolute() else root / source_path
        ).resolve()
        if source == root:
            raise ConfigError(
                path,
                f"{label}.source",
                "must not be the project root",
                hint="Choose a specific file or subdirectory.",
            )
        destination = (
            _default_extra_destination(root, source)
            if raw_destination is None
            else _normalize_extra_destination(raw_destination, label, path)
        )
        entries.append(ExtraResource(source=source, destination=destination))
    return tuple(entries)


def _parse_artifact_name(build: dict[str, Any], path: Path) -> str | None:
    raw = build.get("artifact_name")
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(
            path,
            "build.artifact_name",
            "must be a non-empty string",
            hint='Example: "{name}-{version}-{platform}".',
        )
    template = raw.strip()
    if "/" in template or "\\" in template:
        raise ConfigError(
            path,
            "build.artifact_name",
            "must not contain path separators",
            hint="Use placeholders such as {name}, {version}, {platform}, {arch}, {format}.",
        )
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError as exc:
        raise ConfigError(
            path,
            "build.artifact_name",
            f"is invalid: {exc}",
            hint="Check braces and placeholder syntax.",
        ) from exc
    for _literal, field_name, format_spec, conversion in parsed:
        if field_name is None:
            continue
        if field_name not in ARTIFACT_NAME_FIELDS:
            allowed = ", ".join(sorted(ARTIFACT_NAME_FIELDS))
            raise ConfigError(
                path,
                "build.artifact_name",
                f"has unknown placeholder {{{field_name}}}",
                hint=f"Allowed placeholders: {allowed}.",
            )
        if format_spec or conversion:
            raise ConfigError(
                path,
                "build.artifact_name",
                "does not support format specs or conversions",
                hint="Use simple placeholders like {name} instead of {name:>10}.",
            )
    return template


def _parse_stdlib_modules(
    build: dict[str, Any], key: str, path: Path
) -> tuple[str, ...]:
    modules: list[str] = []
    for raw in _build_string_list(build, key, path):
        name = raw.strip()
        parts = name.split(".")
        if not name or any(not part.isidentifier() for part in parts):
            raise ConfigError(
                path,
                f"build.{key}",
                f"entries must be dotted Python module names, got {raw!r}",
                hint='Example: ["sqlite3", "email.parser"].',
            )
        modules.append(name)
    return tuple(modules)


def _parse_fast_options(
    project_root: Path, build: dict[str, Any], path: Path
) -> FastBuildOptions:
    precompile = _require_bool(
        build.get("precompile"), path, "build.precompile", default=True
    )
    prune_stdlib = _require_bool(
        build.get("prune_stdlib"), path, "build.prune_stdlib", default=True
    )
    bytecode_only = _require_bool(
        build.get("bytecode_only"), path, "build.bytecode_only", default=True
    )
    prune_pywin32 = _require_bool(
        build.get("prune_pywin32"), path, "build.prune_pywin32", default=True
    )

    def _paths(key: str) -> tuple[Path, ...]:
        return tuple(
            (project_root / raw).resolve()
            for raw in _build_string_list(build, key, path)
        )

    raw_icon = build.get("icon")
    if raw_icon is None:
        icon = None
    else:
        icon_text = _require_str(raw_icon, path, "build.icon")
        icon = (project_root / icon_text).resolve()

    raw_bundle = build.get("bundle", "dir")
    bundle_text = _require_str(raw_bundle, path, "build.bundle", default="dir")
    bundle = bundle_text.lower()
    if bundle not in _BUNDLE_FORMATS:
        raise ConfigError(
            path,
            "build.bundle",
            f"must be one of: {', '.join(sorted(_BUNDLE_FORMATS))}",
            hint='Example: bundle = "dir".',
        )

    raw_publisher = build.get("publisher")
    publisher = (
        None
        if raw_publisher is None
        else _require_str(raw_publisher, path, "build.publisher")
    )

    sign = _require_bool(build.get("sign"), path, "build.sign", default=True)

    raw_identity = build.get("signing_identity")
    signing_identity = (
        None
        if raw_identity is None
        else _require_str(raw_identity, path, "build.signing_identity")
    )

    hardened_runtime = build.get("hardened_runtime")
    if hardened_runtime is not None and not isinstance(hardened_runtime, bool):
        raise ConfigError(
            path,
            "build.hardened_runtime",
            f"must be a boolean, got {_type_name(hardened_runtime)}",
            hint="Use true or false (without quotes).",
        )

    raw_entitlements = build.get("entitlements")
    if raw_entitlements is None:
        entitlements = None
    else:
        entitlements_text = _require_str(raw_entitlements, path, "build.entitlements")
        entitlements = (project_root / entitlements_text).resolve()

    notarize = _require_bool(
        build.get("notarize"), path, "build.notarize", default=False
    )

    raw_notary_profile = build.get("notarize_keychain_profile")
    notarize_keychain_profile = (
        None
        if raw_notary_profile is None
        else _require_str(raw_notary_profile, path, "build.notarize_keychain_profile")
    )

    return FastBuildOptions(
        include_packages=_build_string_list(build, "include_packages", path),
        exclude_packages=_build_string_list(build, "exclude_packages", path),
        extras=_build_string_list(build, "extras", path),
        hookspath=_paths("hookspath"),
        runtime_hooks=_paths("runtime_hooks"),
        precompile=precompile,
        bytecode_only=bytecode_only,
        prune_stdlib=prune_stdlib,
        prune_pywin32=prune_pywin32,
        include_stdlib=_parse_stdlib_modules(build, "include_stdlib", path),
        exclude_stdlib=_parse_stdlib_modules(build, "exclude_stdlib", path),
        icon=icon,
        files=_parse_file_patterns(build, path),
        extra_resources=_parse_extra_resources(project_root, build, path),
        after_pack=_command_list(build, "after_pack", path),
        after_sign=_command_list(build, "after_sign", path),
        artifact_name=_parse_artifact_name(build, path),
        bundle=bundle,
        publisher=publisher,
        sign=sign,
        signing_identity=signing_identity,
        hardened_runtime=hardened_runtime,
        entitlements=entitlements,
        notarize=notarize,
        notarize_keychain_profile=notarize_keychain_profile,
    )


def _parse_dev_url(raw: str, path: Path, key: str) -> tuple[str, int]:
    from urllib.parse import urlparse

    from pywing.security import is_loopback_host

    text = raw.strip()
    parsed = urlparse(text if "://" in text else f"http://{text}")
    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        raise ConfigError(
            path,
            key,
            f"must be an http(s) URL, got {raw!r}",
            hint='Use a URL such as "http://127.0.0.1:5173".',
        )
    host = (parsed.hostname or "127.0.0.1").lower()
    if not is_loopback_host(host):
        raise ConfigError(
            path,
            key,
            f"must be a loopback host, got {host!r}",
            hint=(
                "Use 127.0.0.1, localhost, or ::1. Remote pages belong in "
                "[security] remote_origins, not dev_url."
            ),
        )
    port_text = ""
    netloc = parsed.netloc.rsplit("@", 1)[-1]
    if netloc.startswith("["):
        _, _, rest = netloc.partition("]")
        if rest.startswith(":"):
            port_text = rest[1:]
    elif ":" in netloc:
        port_text = netloc.rsplit(":", 1)[-1]
    if port_text:
        try:
            port = int(port_text)
        except ValueError as exc:
            raise ConfigError(
                path,
                key,
                f"port must be an integer, got {port_text!r}",
                hint='Use a URL such as "http://127.0.0.1:5173".',
            ) from exc
    else:
        port = 5173
    if not 1 <= port <= 65535:
        raise ConfigError(
            path,
            key,
            f"port must be between 1 and 65535, got {port}",
            hint='Use a URL such as "http://127.0.0.1:5173".',
        )
    return host, port


_APP_FIELDS = {
    "name",
    "entry",
    "title",
    "width",
    "height",
    "url",
    "ui",
    "material",
    "bundle_id",
    "frontend_dir",
    "dev_url",
}
_BUILD_FIELDS = {
    "output",
    "frontend_dir",
    "frontend_dist",
    "dev_url",
    "before_dev_command",
    "before_build_command",
    "include_packages",
    "exclude_packages",
    "extras",
    "hookspath",
    "runtime_hooks",
    "precompile",
    "bytecode_only",
    "prune_stdlib",
    "prune_pywin32",
    "include_stdlib",
    "exclude_stdlib",
    "icon",
    "files",
    "extra_resources",
    "after_pack",
    "after_sign",
    "artifact_name",
    "bundle",
    "publisher",
    "sign",
    "signing_identity",
    "hardened_runtime",
    "entitlements",
    "notarize",
    "notarize_keychain_profile",
}
_SECURITY_FIELDS = {
    "remote_origins",
}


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

    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            toml_path,
            "file",
            f"invalid TOML: {exc}",
            hint="Check the TOML syntax near the reported line.",
        ) from exc

    app = data.get("app") or {}
    build = data.get("build") or {}
    plugins = data.get("plugins") or {}
    security = data.get("security") or {}
    if not isinstance(app, dict):
        raise ConfigError(
            toml_path,
            "app",
            f"must be a table, got {_type_name(app)}",
            hint="Use [app] to start the application section.",
        )
    if not isinstance(build, dict):
        raise ConfigError(
            toml_path,
            "build",
            f"must be a table, got {_type_name(build)}",
            hint="Use [build] to start the build section.",
        )
    if not isinstance(plugins, dict):
        raise ConfigError(
            toml_path,
            "plugins",
            f"must be a table, got {_type_name(plugins)}",
            hint="Use [plugins] to start the plugins section.",
        )
    if not isinstance(security, dict):
        raise ConfigError(
            toml_path,
            "security",
            f"must be a table, got {_type_name(security)}",
            hint="Use [security] to start the security section.",
        )

    _warn_unknown_fields(app, _APP_FIELDS, "app", toml_path)
    _warn_unknown_fields(build, _BUILD_FIELDS, "build", toml_path)
    _warn_unknown_fields(security, _SECURITY_FIELDS, "security", toml_path)

    from pywing.security import SecurityPolicy, UntrustedUrlError, parse_remote_origins

    try:
        remote_origins = parse_remote_origins(security.get("remote_origins"))
    except ValueError as exc:
        raise ConfigError(
            toml_path,
            "security.remote_origins",
            str(exc),
            hint='Use origins such as remote_origins = ["https://app.example.com"].',
        ) from exc
    security_policy = SecurityPolicy.from_origins(remote_origins)

    name = _require_str(
        app.get("name"), toml_path, "app.name", default=project_root.name
    )
    ui = _require_str(app.get("ui"), toml_path, "app.ui", default="web").strip().lower()
    if ui not in ("web", "native"):
        raise ConfigError(
            toml_path,
            "app.ui",
            f"must be 'web' or 'native', got {ui!r}",
            hint='Set ui = "web" or ui = "native".',
        )
    entry_rel = _require_str(
        app.get("entry"),
        toml_path,
        "app.entry",
        default="src-pywing/main.py",
    )
    entry = (project_root / entry_rel).resolve()
    if (
        require_entry
        and not entry.is_file()
        and not entry.with_suffix(".pyc").is_file()
    ):
        raise FileNotFoundError(f"entry not found: {entry}")

    frontend_rel = _require_str(
        build.get("frontend_dir") or app.get("frontend_dir"),
        toml_path,
        "build.frontend_dir",
        default=DEFAULT_FRONTEND_DIR,
    )
    frontend_dir = (project_root / frontend_rel).resolve()
    frontend_dist = (
        project_root
        / _require_str(
            build.get("frontend_dist"),
            toml_path,
            "build.frontend_dist",
            default=DEFAULT_FRONTEND_DIST,
        )
    ).resolve()

    raw_dev_url = build.get("dev_url") or app.get("dev_url")
    dev_url = (
        _require_str(raw_dev_url, toml_path, "build.dev_url", allow_empty=True)
        if raw_dev_url is not None
        else None
    )
    if dev_url is not None:
        dev_url = dev_url.rstrip("/")
    if dev_url == "":
        dev_url = None
    host, port = (
        _parse_dev_url(dev_url, toml_path, "build.dev_url")
        if dev_url is not None
        else ("127.0.0.1", 5173)
    )
    before_dev_command = _require_str(
        build.get("before_dev_command"),
        toml_path,
        "build.before_dev_command",
        allow_empty=True,
        default="",
    )
    before_build_command = _require_str(
        build.get("before_build_command"),
        toml_path,
        "build.before_build_command",
        allow_empty=True,
        default="",
    )
    if before_dev_command and dev_url is None:
        raise ConfigError(
            toml_path,
            "build.before_dev_command",
            "requires dev_url",
            hint='Set dev_url, e.g. dev_url = "http://127.0.0.1:5173".',
        )
    raw_bundle_id = app.get("bundle_id")
    bundle_id = (
        None
        if raw_bundle_id is None
        else _require_str(raw_bundle_id, toml_path, "app.bundle_id")
    )
    app_url = _require_str(
        app.get("url"),
        toml_path,
        "app.url",
        default="about:blank" if ui == "native" else "pywing://localhost/",
    )
    from pywing.security import has_url_scheme

    if ui == "web" and has_url_scheme(app_url):
        try:
            security_policy.require_trusted_url(
                app_url, what="[app].url", dev=False
            )
        except UntrustedUrlError as exc:
            raise ConfigError(
                toml_path,
                "app.url",
                str(exc),
                hint=(
                    "Use pywing://localhost/ for packaged assets, or list the "
                    "origin under [security] remote_origins."
                ),
            ) from exc

    return PywingProject(
        root=project_root,
        name=name,
        entry=entry,
        title=_require_str(
            app.get("title"), toml_path, "app.title", default=name
        ),
        width=_require_int(
            app.get("width"),
            toml_path,
            "app.width",
            default=960,
            minimum=100,
            maximum=10000,
        ),
        height=_require_int(
            app.get("height"),
            toml_path,
            "app.height",
            default=640,
            minimum=100,
            maximum=10000,
        ),
        url=app_url,
        frontend_dir=frontend_dir,
        frontend_dist=frontend_dist,
        dev_url=dev_url,
        dev_host=host,
        dev_port=port,
        output_dir=(
            project_root
            / _require_str(
                build.get("output"), toml_path, "build.output", default="dist"
            )
        ).resolve(),
        before_dev_command=before_dev_command,
        before_build_command=before_build_command,
        plugins=dict(plugins),
        fast_options=_parse_fast_options(project_root, build, toml_path),
        bundle_id=bundle_id,
        remote_origins=remote_origins,
        ui=ui,
        material=_require_str(
            app.get("material"), toml_path, "app.material", default=""
        ).strip() or None,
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
        except ConfigError:
            raise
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

    Also handles flat packaged layouts where ``main.py`` sits next to bundled
    ``dist-frontend/`` or ``pywing.toml``.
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
