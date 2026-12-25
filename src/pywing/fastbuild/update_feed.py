"""Build-time generation of signed updater manifests and runtime metadata."""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pywing.plugins.updater import (
    INFO_FILENAME,
    PRIVATE_KEY_ENV,
    PRIVATE_KEY_FILE_ENV,
    REQUIRE_KEY_ENV,
    updater,
    updater_options_from_config,
)
from pywing.project import PywingProject
from pywing.update_manifest import (
    MANIFEST_SCHEMA_VERSION,
    feed_filename,
    public_key_for_private,
    sha256_file,
    sign_manifest,
)

from .runtime import LogFn, say
from .wininstaller import default_bundle_id


def _default_tokens() -> tuple[str, str]:
    if sys.platform == "win32":
        plat = "windows"
    elif sys.platform == "darwin":
        plat = "macos"
    elif sys.platform.startswith("linux"):
        plat = "linux"
    else:
        plat = sys.platform or "unknown"
    machine = platform.machine().lower()
    arch = (
        "arm64"
        if machine in {"arm64", "aarch64"}
        else "x64"
        if machine in {"x86_64", "amd64", "x64"}
        else machine or "unknown"
    )
    return plat, arch


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".pywing-update-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def _env_flag(value: str | None) -> bool:
    return bool(value and value.strip().lower() in {"1", "true", "yes", "on"})


def _resolve_version(plugin: Any, project: PywingProject) -> str:
    version = plugin.resolve_version(project.root)
    if not version:
        raise RuntimeError(
            "updater plugin is enabled but no app version could be resolved; "
            "set [plugins.updater].version or pyproject.toml [project].version"
        )
    return version


def _load_private_key(env: Mapping[str, str]) -> str | None:
    inline = (env.get(PRIVATE_KEY_ENV) or "").strip()
    if inline:
        return inline
    key_file = (env.get(PRIVATE_KEY_FILE_ENV) or "").strip()
    if not key_file:
        return None
    path = Path(key_file).expanduser()
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError(f"could not read update private key file {path}: {exc}") from exc


def write_update_runtime_info(
    project: PywingProject,
    app_dir: Path,
    *,
    platform_token: str,
    arch_token: str,
) -> Path | None:
    """Write trusted build metadata into ``app/`` before manifest hashing."""
    options = updater_options_from_config(project.plugins)
    if options is None:
        return None
    plugin = updater(**options)
    version = _resolve_version(plugin, project)
    data = {
        "version": version,
        "app_id": default_bundle_id(project),
        "channel": plugin.channel,
        "platform": platform_token,
        "arch": arch_token,
    }
    return _atomic_write_json(app_dir / INFO_FILENAME, data)


def _clear_stale_feed(project: PywingProject, plat: str, arch: str) -> None:
    (project.output_dir / feed_filename(plat, arch)).unlink(missing_ok=True)


def write_update_feed(
    project: PywingProject,
    result: Path,
    *,
    bundle_format: str,
    platform_token: str | None = None,
    arch_token: str | None = None,
    output_dir: Path | None = None,
    log: LogFn | None = None,
    env: Mapping[str, str] | None = None,
) -> Path | None:
    """Write a signed ``update-<platform>-<arch>.json`` next to a built installer."""
    options = updater_options_from_config(project.plugins)
    if options is None:
        return None
    default_plat, default_arch = _default_tokens()
    plat = platform_token or default_plat
    arch = arch_token or default_arch
    if bundle_format != "installer" or plat != "windows":
        _clear_stale_feed(project, plat, arch)
        say(
            log,
            f"[updates] bundle format {bundle_format!r} on {plat} is not an update "
            "installer yet; skipping update manifest",
        )
        return None

    plugin = updater(**options)
    version = _resolve_version(plugin, project)
    env_map = os.environ if env is None else env
    private_key_b64 = _load_private_key(env_map)
    if not private_key_b64:
        if _env_flag(env_map.get(REQUIRE_KEY_ENV)):
            raise RuntimeError(
                f"{REQUIRE_KEY_ENV} is enabled but no update signing private key is "
                f"set ({PRIVATE_KEY_ENV} or {PRIVATE_KEY_FILE_ENV})"
            )
        _clear_stale_feed(project, plat, arch)
        say(
            log,
            f"[updates] signing key not set ({PRIVATE_KEY_ENV}); skipping update manifest",
        )
        return None

    derived_public = public_key_for_private(private_key_b64)
    if derived_public != plugin.public_key:
        raise RuntimeError(
            "update signing private key does not match [plugins.updater].public_key; "
            "refusing to sign a feed the installed app could not verify"
        )
    if not result.is_file():
        raise RuntimeError(f"update installer artifact does not exist: {result}")

    digest, size = sha256_file(result)
    payload = {
        "schema": MANIFEST_SCHEMA_VERSION,
        "app_id": default_bundle_id(project),
        "channel": plugin.channel,
        "platform": plat,
        "arch": arch,
        "version": version,
        "published_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "kind": "inno-installer",
        "url": result.name,
        "size": size,
        "sha256": digest,
    }
    signed = sign_manifest(payload, private_key_b64)
    target_dir = output_dir or project.output_dir
    out_path = _atomic_write_json(
        target_dir / feed_filename(plat, arch), signed
    )
    say(
        log,
        f"[updates] signed update manifest: {out_path.name} "
        f"(version {version}, {size} bytes)",
    )
    return out_path
