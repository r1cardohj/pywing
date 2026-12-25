"""Official opt-in ``updater`` plugin (experimental).

Slice 1 provides validated updater configuration, runtime version metadata and
a namespaced ``info`` command; update checking/download/install IPC commands and
runtime download application land in the follow-up runtime slice. Builds sign
the update manifest using ``pywing.plugins.updater`` trust-root configuration
from ``[plugins.updater]`` and private key material supplied only through build
environment variables (never committed to the shipped ``pywing.toml``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pywing.plugins.base import Plugin
from pywing.update_manifest import (
    app_version_from_pyproject,
    decode_public_key,
    encode_public_key,
    normalize_version,
    validate_channel,
    validate_feed_url,
)

INFO_FILENAME = "updater-info.json"
PRIVATE_KEY_ENV = "PYWING_UPDATE_PRIVATE_KEY"
PRIVATE_KEY_FILE_ENV = "PYWING_UPDATE_PRIVATE_KEY_FILE"
REQUIRE_KEY_ENV = "PYWING_UPDATE_REQUIRE_KEY"


def updater_options_from_config(
    plugins_config: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Extract enabled built-in ``updater`` options without ``enabled``/``factory``."""
    value = (plugins_config or {}).get("updater")
    if value is None or value is False:
        return None
    if value is True:
        return {}
    if not isinstance(value, dict):
        raise ValueError("[plugins.updater] must be true, false, or a table of options")
    options = dict(value)
    enabled = options.pop("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("[plugins.updater] enabled must be a boolean")
    if not enabled or "factory" in options:
        # A custom factory named "updater" is not the built-in updater plugin.
        return None
    return options


def _load_bundle_info(base_dir: Path) -> dict[str, Any]:
    path = base_dir / INFO_FILENAME
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


class UpdaterPlugin(Plugin):
    name = "updater"

    def __init__(
        self,
        *,
        public_key: str,
        url: str,
        channel: str = "stable",
        version: str | None = None,
    ) -> None:
        super().__init__()
        try:
            raw_pub = decode_public_key(public_key)
        except ValueError as exc:
            raise ValueError(f"{exc}; run `pyw update-keygen` to generate a key pair") from exc
        self.public_key = encode_public_key(raw_pub)
        self.url = validate_feed_url(url)
        self.channel = validate_channel(channel)
        self._version = normalize_version(version) if version is not None else None
        self._bundle_info: dict[str, Any] = {}
        self._base_dir: Path | None = None

    def commands(self) -> dict[str, Any]:
        return {"info": self.info}

    def on_startup(self, ctx: Any) -> bool:
        self._base_dir = Path(ctx.base_dir)
        self._bundle_info = _load_bundle_info(self._base_dir)
        self.resolve_version(self._base_dir)
        return True

    def resolve_version(self, root: Path | None = None) -> str | None:
        if self._version is not None:
            return self._version
        bundle_info = self._bundle_info or (_load_bundle_info(root) if root else {})
        bundled = bundle_info.get("version")
        if isinstance(bundled, str) and bundled:
            self._version = normalize_version(bundled)
            return self._version
        candidate_root = root or self._base_dir
        if candidate_root is not None:
            pyproject_version = app_version_from_pyproject(candidate_root)
            if pyproject_version:
                self._version = normalize_version(pyproject_version)
                return self._version
        return None

    def info(self) -> dict[str, Any]:
        return {
            "plugin": self.name,
            "url": self.url,
            "channel": self.channel,
            "version": self.resolve_version(),
            "app_id": self._bundle_info.get("app_id"),
            "platform": self._bundle_info.get("platform"),
            "arch": self._bundle_info.get("arch"),
            "public_key": self.public_key,
        }


def updater(
    *,
    public_key: str,
    url: str,
    channel: str = "stable",
    version: str | None = None,
) -> UpdaterPlugin:
    """Create the official ``updater`` plugin (experimental)."""
    return UpdaterPlugin(
        public_key=public_key,
        url=url,
        channel=channel,
        version=version,
    )
