"""Official opt-in ``updater`` plugin (experimental).

Trust-root public key, feed URL and channel are configured in
``[plugins.updater]`` (or via :func:`updater`). Runtime operations run on
worker threads (never on the UI thread) and report progress through the
``updater-event`` event and status snapshots returned to IPC callers.

Signed manifest builds, feed checking, hash-verified streaming downloads with
cancellation, rollback and replay protection, skip-version / automatic-check
preferences, and a bundled default update window served at
``pywing://localhost/__pywing_updater__/``. In-place installation supports
Windows Inno Setup installers (via an external PowerShell helper) and macOS
``.app`` ZIP bundles (via an external ``ditto`` + rename-swap shell helper)
after the old app process exits, so runtime files are never locked or mutated
by the running interpreter.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin
from pywing.protocol import UPDATER_WINDOW_URL
from pywing.security import is_dev_session
from pywing.update_manifest import (
    UpdateManifestError,
    app_version_from_pyproject,
    decode_public_key,
    default_app_id,
    encode_public_key,
    feed_filename,
    is_newer_version,
    normalize_version,
    resolve_update_url,
    sha256_file,
    update_platform_tokens,
    validate_channel,
    validate_download_url,
    validate_feed_url,
    verify_manifest,
)
from pywing.updater_strings import resolve_language, strings_for

INFO_FILENAME = "updater-info.json"
PRIVATE_KEY_ENV = "PYWING_UPDATE_PRIVATE_KEY"
PRIVATE_KEY_FILE_ENV = "PYWING_UPDATE_PRIVATE_KEY_FILE"
REQUIRE_KEY_ENV = "PYWING_UPDATE_REQUIRE_KEY"

UPDATER_EVENT = "updater-event"
MAX_MANIFEST_BYTES = 1024 * 1024
_CHUNK_BYTES = 256 * 1024
_UPDATER_STATUS_HEIGHTS = {
    "idle": 156,
    "checking": 156,
    "up-to-date": 172,
    "cancelled": 156,
    "downloading": 176,
    "installing": 156,
    "error": 192,
    "downloaded": 176,
}
_MACOS_TITLEBAR_HEIGHT = 28


class _DownloadCancelled(Exception):
    pass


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


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _safe_error(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} from update server"
    if isinstance(exc, urllib.error.URLError):
        reason = str(exc.reason)
        return f"network error: {reason[:180]}"
    if isinstance(exc, TimeoutError):
        return "update request timed out"
    if isinstance(exc, (UpdateManifestError, RuntimeError, ValueError)):
        return str(exc)[:300]
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".pywing-updater-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class UpdaterPlugin(Plugin):
    name = "updater"

    def __init__(
        self,
        *,
        public_key: str,
        url: str,
        channel: str = "stable",
        version: str | None = None,
        app_id: str | None = None,
        auto_check: bool = False,
        check_interval_hours: float = 24.0,
        timeout: float = 15.0,
        language: str = "auto",
        app_name: str | None = None,
        icon: str | None = None,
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
        self._app_id_override = (
            str(app_id).strip() if isinstance(app_id, str) and app_id.strip() else None
        )
        if not isinstance(auto_check, bool):
            raise ValueError("auto_check must be a boolean")
        self._auto_check_option = auto_check
        hours = float(check_interval_hours)
        if not 0.01 <= hours <= 24 * 30:
            raise ValueError("check_interval_hours must be between 0.01 and 720")
        self._interval_hours = hours
        secs = float(timeout)
        if not 1.0 <= secs <= 120.0:
            raise ValueError("timeout must be between 1 and 120 seconds")
        self._timeout = secs

        default_plat, default_arch = update_platform_tokens()
        self._platform = default_plat
        self._arch = default_arch
        self._base_dir: Path | None = None
        self._bundle_info: dict[str, Any] = {}
        self._prefs_cache: dict[str, Any] | None = None
        self._prefs_override: Path | None = None

        self._lock = threading.RLock()
        self._busy: str | None = None
        self._last_operation: str | None = None
        self._cancel_event = threading.Event()
        self._pending_manifest: dict[str, Any] | None = None
        self._asset_url: str | None = None
        self._downloaded_file: Path | None = None
        self._downloaded_manifest: dict[str, Any] | None = None

        self._state = "idle"
        self._available_version: str | None = None
        self._notes = ""
        self._progress: float | None = None
        self._downloaded_bytes = 0
        self._total_bytes = 0
        self._speed_bps = 0.0
        self._error: str | None = None
        self.language = resolve_language(language)
        self._strings = strings_for(self.language)
        self._app_name_override = (
            str(app_name).strip() if isinstance(app_name, str) and app_name.strip() else None
        )
        self._app_title: str | None = None
        self.icon = str(icon).strip() if isinstance(icon, str) and icon.strip() else None
        self._icon_data_url: str | None = None

        self._timer_lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self._ui_lock = threading.Lock()
        self._ui_window_id: int | None = None
        self._last_fit: tuple[int, int] | None = None
        self._native_controller: Any = None
        self._app_theme = "system"

    # ------------------------------------------------------------------ config & prefs

    def commands(self) -> dict[str, Any]:
        return {
            "info": self.info,
            "check": self.check,
            "download": self.download,
            "cancel_download": self.cancel_download,
            "install": self.install,
            "skip_version": self.skip_version,
            "set_automatic_checks": self.set_automatic_checks,
            "set_automatic_downloads": self.set_automatic_downloads,
            "open_window": self.open_window,
        }

    def on_startup(self, ctx: Any) -> bool:
        self._closed = False
        self._base_dir = Path(ctx.base_dir)
        self._bundle_info = _load_bundle_info(self._base_dir)
        if isinstance(self._bundle_info.get("platform"), str):
            self._platform = self._bundle_info["platform"]
        if isinstance(self._bundle_info.get("arch"), str):
            self._arch = self._bundle_info["arch"]
        app_obj = getattr(ctx, "app", None)
        options_obj = getattr(app_obj, "options", None)
        title_obj = getattr(options_obj, "title", None)
        if isinstance(title_obj, str) and title_obj.strip():
            self._app_title = title_obj.strip()
        theme_obj = getattr(options_obj, "theme", None)
        if isinstance(theme_obj, str) and theme_obj.strip():
            self._app_theme = theme_obj.strip().lower()
        self.resolve_version(self._base_dir)
        self._load_prefs()
        self._load_icon_data_url()
        if self._automatic_checks_enabled() and not is_dev_session():
            self._schedule_auto_check(10.0)
        return True

    def on_shutdown(self) -> None:
        self._closed = True
        self._cancel_event.set()
        self._cancel_timer()

    def resolve_version(self, root: Path | None = None) -> str | None:
        with self._lock:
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

    def _expected_app_id(self) -> str:
        if self._app_id_override:
            return self._app_id_override
        bundled = self._bundle_info.get("app_id")
        if isinstance(bundled, str) and bundled:
            return bundled
        root = self._base_dir or Path.cwd()
        name = root.name or "app"
        return default_app_id(name, None)

    def _data_root(self) -> Path:
        override = os.environ.get("PYWING_UPDATER_DATA_DIR", "").strip()
        if override:
            return Path(override).expanduser()
        safe_app = re.sub(r"[^A-Za-z0-9._-]+", "-", self._expected_app_id())
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        return base / "pywing-updater" / safe_app

    def _prefs_path(self) -> Path:
        if self._prefs_override is not None:
            return self._prefs_override
        return self._data_root() / "preferences.json"

    def _load_prefs(self) -> dict[str, Any]:
        with self._lock:
            if self._prefs_cache is not None:
                return dict(self._prefs_cache)
            path = self._prefs_path()
            data: dict[str, Any] = {}
            if path.is_file():
                try:
                    parsed = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        data = parsed
                except (OSError, json.JSONDecodeError):
                    data = {}
            self._prefs_cache = dict(data)
            return data

    def _save_prefs(self, **changes: Any) -> None:
        with self._lock:
            data = self._load_prefs()
            data.update(changes)
            self._prefs_cache = dict(data)
            _atomic_write_json(self._prefs_path(), data)

    def _expected_app_name(self) -> str:
        if self._app_name_override:
            return self._app_name_override
        bundled = self._bundle_info.get("app_name")
        if isinstance(bundled, str) and bundled:
            return bundled
        if self._app_title:
            return self._app_title
        return (self._base_dir or Path.cwd()).name

    def _automatic_checks_enabled(self) -> bool:
        prefs = self._load_prefs()
        value = prefs.get("automatic_checks", self._auto_check_option)
        return bool(value)

    def _automatic_downloads_enabled(self) -> bool:
        prefs = self._load_prefs()
        value = prefs.get("automatic_downloads", True)
        return bool(value)

    def _load_icon_data_url(self) -> None:
        if not self.icon or self._base_dir is None:
            return
        candidate = Path(self.icon)
        if not candidate.is_absolute():
            candidate = self._base_dir / candidate
        try:
            if not candidate.is_file() or candidate.stat().st_size > 512 * 1024:
                return
            suffix = candidate.suffix.lower()
            mime = {
                ".png": "image/png",
                ".ico": "image/x-icon",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".svg": "image/svg+xml",
            }.get(suffix, "application/octet-stream")
            b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
            self._icon_data_url = f"data:{mime};base64,{b64}"
        except OSError:
            self._icon_data_url = None

    # ------------------------------------------------------------------ public state

    def _public_state(self) -> dict[str, Any]:
        prefs = self._load_prefs()
        return {
            "plugin": self.name,
            "state": self._state,
            "url": self.url,
            "channel": self.channel,
            "version": self.resolve_version(),
            "availableVersion": self._available_version,
            "notes": self._notes,
            "progress": self._progress,
            "downloadedBytes": self._downloaded_bytes,
            "totalBytes": self._total_bytes,
            "speedBytesPerSec": self._speed_bps,
            "error": self._error,
            "language": self.language,
            "strings": dict(self._strings),
            "skippedVersion": prefs.get("skipped_version"),
            "lastCheck": prefs.get("last_check"),
            "automaticChecks": self._automatic_checks_enabled(),
            "appName": self._expected_app_name(),
            "iconDataUrl": self._icon_data_url,
            "automaticDownloads": self._automatic_downloads_enabled(),
            "app_id": self._expected_app_id(),
            "platform": self._platform,
            "arch": self._arch,
            "public_key": self.public_key,
            "canInstall": self._can_install(),
            "devBuild": is_dev_session(),
            "operation": self._last_operation,
        }

    def info(self) -> dict[str, Any]:
        snapshot = self._public_state()
        self._push_native_state(snapshot)
        self._maybe_fit_window(snapshot)
        return snapshot

    def _emit_state(self) -> dict[str, Any]:
        snapshot = self._public_state()
        self._push_native_state(snapshot)
        emit(UPDATER_EVENT, snapshot)
        return snapshot

    def _set_status(self, **changes: Any) -> dict[str, Any]:
        with self._lock:
            mapping = {
                "state": "_state",
                "availableVersion": "_available_version",
                "notes": "_notes",
                "progress": "_progress",
                "speedBytesPerSec": "_speed_bps",
                "downloadedBytes": "_downloaded_bytes",
                "totalBytes": "_total_bytes",
                "error": "_error",
            }
            for key, attr in mapping.items():
                if key in changes:
                    setattr(self, attr, changes[key])
            snapshot = self._public_state()
        self._push_native_state(snapshot)
        self._maybe_fit_window(snapshot)
        emit(UPDATER_EVENT, snapshot)
        return snapshot

    def _push_native_state(self, snapshot: dict[str, Any]) -> None:
        ctrl = self._native_controller
        if ctrl is not None:
            try:
                ctrl.apply_snapshot(snapshot)
            except Exception:  # noqa: BLE001 — native view may be closing
                pass

    def _maybe_fit_window(self, snapshot: dict[str, Any]) -> None:
        with self._ui_lock:
            window_id = self._ui_window_id
        if not window_id:
            return
        target_w = 640 if (
            snapshot.get("state") == "available" and snapshot.get("notes")
        ) else 520
        if target_w == 640:
            default_h = 480
        elif snapshot.get("state") == "available":
            default_h = 224
        else:
            default_h = _UPDATER_STATUS_HEIGHTS.get(snapshot.get("state"), 156)
        native_ctrl = self._native_controller
        if native_ctrl is not None and window_id == native_ctrl.window_id:
            target_h = self._measure_native_client_height(window_id) or default_h
        else:
            target_h = default_h
        try:
            from pywing.window_api import get_window

            ctrl = get_window()
            outer_w, outer_h = self._client_to_outer(window_id, target_w, target_h)
            size_key = (outer_w, outer_h)
            with self._ui_lock:
                if self._last_fit == size_key and self._ui_window_id == window_id:
                    return
                self._last_fit = size_key
            ctrl.set_size(outer_w, outer_h, window=window_id)
            ctrl.center(window=window_id)
        except Exception:  # noqa: BLE001 — window may have closed or Mock controller
            return

    @staticmethod
    def _measure_native_client_height(window_id: int) -> int | None:
        import math

        try:
            from pywing.ui.protocol import NodeKind
            from pywing.window_api import get_window

            ctrl = get_window()
            ctx = getattr(ctrl, "window_states", {}).get(int(window_id), {}).get("context")
            if ctx is None:
                return None
            nodes = ctx.snapshot()
            button_kind = int(NodeKind.BUTTON)
            bottoms = [
                float(n["bounds"]["y"]) + float(n["bounds"]["height"])
                for n in nodes
                if n.get("kind") == button_kind and n.get("bounds")
            ]
            if not bottoms:
                return None
            # Native root Column has bottom padding 22 below the button row.
            return max(120, math.ceil(max(bottoms) + 22.0))
        except Exception:  # noqa: BLE001 — fall back to fixed height table
            return None

    @staticmethod
    def _client_to_outer(window_id: int, target_cw: int, target_ch: int) -> tuple[int, int]:
        # macOS set_size/setFrame measures the outer frame, whereas target heights
        # here are content (webview) heights; add the standard title bar height.
        if sys.platform == "darwin":
            return target_cw, target_ch + _MACOS_TITLEBAR_HEIGHT
        if sys.platform != "win32":
            return target_cw, target_ch
        try:
            import ctypes

            from pywing.window_api import get_window

            class _Rect(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            rect = _Rect()
            if not ctypes.windll.user32.GetClientRect(int(window_id), ctypes.byref(rect)):
                return target_cw, target_ch
            client_w = rect.right - rect.left
            client_h = rect.bottom - rect.top
            bounds = get_window().get_bounds(window=window_id)
            delta_w = max(0, int(bounds["width"]) - client_w)
            delta_h = max(0, int(bounds["height"]) - client_h)
            return target_cw + delta_w, target_ch + delta_h
        except Exception:  # noqa: BLE001
            return target_cw, target_ch

    def _fail(self, message: str) -> dict[str, Any]:
        return self._set_status(state="error", error=message, progress=None)

    def _can_install(self) -> bool:
        if not self._bundle_info.get("launcher"):
            return False
        if sys.platform == "win32" and self._platform == "windows":
            return True
        if sys.platform == "darwin" and self._platform == "macos":
            try:
                self._installed_macos_app_path()
            except (OSError, RuntimeError, ValueError):
                return False
            return True
        return False

    def _begin_busy(self, op: str) -> bool:
        with self._lock:
            if self._busy is not None:
                return False
            self._busy = op
            self._last_operation = op
            return True

    def _end_busy(self) -> None:
        with self._lock:
            self._busy = None

    # ------------------------------------------------------------------ check

    def check(self, user_initiated: bool = True) -> dict[str, Any]:
        with self._lock:
            self._last_operation = "check"
        if not self._begin_busy("check"):
            return self.info()
        try:
            # A fresh check invalidates any previously pending/downloaded target
            # immediately so a failed or tampered feed cannot leave one ready.
            with self._lock:
                self._pending_manifest = None
                self._asset_url = None
                self._downloaded_file = None
                self._downloaded_manifest = None
            manifest_url = resolve_update_url(
                self.url, feed_filename(self._platform, self._arch)
            )
            self._set_status(
                state="checking",
                error=None,
                availableVersion=None,
                notes="",
                progress=None,
            )
            raw = self._fetch_manifest(manifest_url)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise UpdateManifestError(f"update manifest is not valid UTF-8 JSON: {exc}") from exc

            verified = verify_manifest(
                parsed,
                self.public_key,
                expected_app_id=self._expected_app_id(),
                expected_channel=self.channel,
                expected_platform=self._platform,
                expected_arch=self._arch,
            )
            current = self.resolve_version()
            if not current:
                raise RuntimeError(
                    "current app version is unknown; set pyproject.toml [project].version "
                    "or [plugins.updater].version"
                )
            self._save_prefs(last_check=_iso_now())

            remote_version = verified["version"]
            if not is_newer_version(remote_version, current):
                return self._set_status(
                    state="up-to-date", error=None, availableVersion=None, progress=None
                )

            prefs = self._load_prefs()
            if not user_initiated and prefs.get("skipped_version") == remote_version:
                return self._set_status(
                    state="up-to-date", error=None, availableVersion=None, progress=None
                )

            asset_url = resolve_update_url(self.url, verified["url"])
            with self._lock:
                self._pending_manifest = verified
                self._asset_url = asset_url
            return self._set_status(
                state="available",
                availableVersion=remote_version,
                notes=str(verified.get("notes") or ""),
                error=None,
                progress=None,
                downloadedBytes=0,
                totalBytes=verified["size"],
            )
        except Exception as exc:  # noqa: BLE001 — surface as updater status
            return self._fail(_safe_error(exc))
        finally:
            self._end_busy()

    def _open_response(self, url: str):
        from pywing import __version__ as pywing_version

        validate_download_url(url)
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"pywing-updater/{pywing_version}", "Accept": "application/json, */*"},
        )
        resp = urllib.request.urlopen(req, timeout=self._timeout)
        try:
            validate_download_url(resp.geturl())
        except BaseException:
            resp.close()
            raise
        return resp

    def _fetch_manifest(self, url: str) -> bytes:
        with self._open_response(url) as resp:
            data = resp.read(MAX_MANIFEST_BYTES + 1)
        if len(data) > MAX_MANIFEST_BYTES:
            raise UpdateManifestError("update manifest exceeds the 1 MiB size limit")
        if not data:
            raise UpdateManifestError("update manifest response was empty")
        return data

    # ------------------------------------------------------------------ download

    def download(self, version: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._last_operation = "download"
            pending = self._pending_manifest
            asset_url = self._asset_url
        if pending is None or asset_url is None:
            return self._fail("no verified update to download; run check first")
        target_version = pending["version"]
        if version is not None and str(version) != target_version:
            return self._fail(f"requested version {version!r} is not the pending update {target_version!r}")
        current = self.resolve_version()
        if current is None or not is_newer_version(target_version, current):
            return self._fail("pending update is not newer than the installed version")

        if not self._begin_busy("download"):
            return self.info()
        part_path: Path | None = None
        try:
            size_expected = pending["size"]
            sha_expected = pending["sha256"]
            self._cancel_event.clear()
            self._set_status(
                state="downloading",
                error=None,
                progress=0.0,
                downloadedBytes=0,
                totalBytes=size_expected,
            )

            dest_dir = self._data_root() / "downloads" / target_version
            dest_dir.mkdir(parents=True, exist_ok=True)
            asset_name = self._asset_filename(pending)
            final_path = dest_dir / asset_name
            part_path = dest_dir / (asset_name + ".part")

            if final_path.is_file() and sha256_file(final_path)[0] == sha_expected:
                with self._lock:
                    self._downloaded_file = final_path
                    self._downloaded_manifest = pending
                return self._set_status(
                    state="downloaded", progress=1.0, downloadedBytes=size_expected, error=None
                )

            digest = hashlib.sha256()
            written = 0
            started_at = time.monotonic()
            last_emit = 0.0
            with self._open_response(asset_url) as resp, part_path.open("wb") as handle:
                while True:
                    if self._cancel_event.is_set():
                        raise _DownloadCancelled
                    chunk = resp.read(_CHUNK_BYTES)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    written += len(chunk)
                    if written > size_expected:
                        raise UpdateManifestError("downloaded update is larger than manifest size")
                    now = time.monotonic()
                    if now - last_emit >= 0.12 or written == size_expected:
                        last_emit = now
                        elapsed = max(0.001, now - started_at)
                        self._set_status(
                            progress=min(1.0, written / size_expected),
                            speedBytesPerSec=written / elapsed,
                            downloadedBytes=written,
                        )
                handle.flush()
                os.fsync(handle.fileno())

            if self._cancel_event.is_set():
                raise _DownloadCancelled
            if written != size_expected or digest.hexdigest() != sha_expected:
                raise UpdateManifestError("downloaded update failed size / SHA-256 verification")

            os.replace(part_path, final_path)
            part_path = None
            with self._lock:
                self._downloaded_file = final_path
                self._downloaded_manifest = pending
            return self._set_status(
                state="downloaded",
                progress=1.0,
                downloadedBytes=written,
                error=None,
            )
        except _DownloadCancelled:
            return self._set_status(
                state="cancelled", progress=None, error=None, downloadedBytes=0
            )
        except Exception as exc:  # noqa: BLE001
            return self._fail(_safe_error(exc))
        finally:
            if part_path is not None:
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    pass
            self._end_busy()

    def cancel_download(self) -> bool:
        with self._lock:
            if self._busy != "download":
                return False
            self._cancel_event.set()
            return True

    @staticmethod
    def _asset_filename(manifest: dict[str, Any]) -> str:
        raw_path = urllib.parse.unquote(urllib.parse.urlparse(manifest["url"]).path)
        name = Path(raw_path).name
        if not name or name in {".", ".."} or any(ch in name for ch in ("/", "\\", "\x00")):
            raise UpdateManifestError(f"unsafe asset filename: {name!r}")
        kind = manifest.get("kind")
        if kind == "inno-installer" and not name.lower().endswith(".exe"):
            raise UpdateManifestError("inno-installer asset must have an .exe filename")
        if kind == "macos-app-zip" and not name.lower().endswith(".zip"):
            raise UpdateManifestError("macos-app-zip asset must have a .zip filename")
        return name

    # ------------------------------------------------------------------ install

    def install(self, version: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._last_operation = "install"
            manifest = self._downloaded_manifest
            path = self._downloaded_file
        if manifest is None or path is None or not path.is_file():
            return self._fail("no downloaded and verified update is ready to install")
        if version is not None and str(version) != manifest["version"]:
            return self._fail(f"downloaded version {manifest['version']!r} does not match {version!r}")

        kind = manifest.get("kind")
        try:
            if path.stat().st_size != manifest["size"] or sha256_file(path)[0] != manifest["sha256"]:
                with self._lock:
                    self._downloaded_file = None
                    self._downloaded_manifest = None
                return self._fail("downloaded installer failed pre-install integrity check")

            if kind == "inno-installer":
                target = self._installed_launcher_path()
            elif kind == "macos-app-zip":
                target = self._installed_macos_app_path()
                bundle_id = self._macos_bundle_identifier(target)
                if bundle_id != manifest["app_id"]:
                    raise RuntimeError(
                        f"installed bundle identifier {bundle_id!r} does not match "
                        f"update app_id {manifest['app_id']!r}"
                    )
            else:
                return self._fail(f"unsupported update artifact kind: {kind!r}")
        except Exception as exc:  # noqa: BLE001
            return self._fail(_safe_error(exc))

        if not self._begin_busy("install"):
            return self.info()
        try:
            self._set_status(state="installing", error=None, progress=1.0)
            if kind == "inno-installer":
                self._launch_inno_update(path, target)
            else:
                self._launch_macos_update(path, target, bundle_id)
            self._schedule_app_quit()
            return self.info()
        except Exception as exc:  # noqa: BLE001
            self._end_busy()
            return self._fail(_safe_error(exc))

    def _installed_launcher_path(self) -> Path:
        if not self._can_install():
            raise RuntimeError(
                "in-place updates are only supported in a packaged Windows Inno installer build"
            )
        base = Path(self._base_dir or Path.cwd()).resolve()
        bundle_root = base if (base / "launcher.conf").is_file() else base.parent
        launcher_name = self._bundle_info.get("launcher")
        if not isinstance(launcher_name, str) or Path(launcher_name).name != launcher_name:
            raise RuntimeError("bundle launcher filename is missing or invalid")
        return bundle_root / launcher_name

    def _launch_inno_update(
        self, installer_path: Path, launcher_path: Path
    ) -> None:
        if sys.platform != "win32":
            raise RuntimeError("inno-installer updates are only supported on Windows")
        work_dir = installer_path.parent
        inno_log = work_dir / "inno-setup.log"
        result_log = work_dir / "install-result.log"
        result_log.unlink(missing_ok=True)
        app_pid = os.getpid()

        script = "\n".join(
            [
                "$ErrorActionPreference = 'SilentlyContinue'",
                f"$appPid = {app_pid}",
                "Wait-Process -Id $appPid -Timeout 60",
                "if (Get-Process -Id $appPid -ErrorAction SilentlyContinue) {",
                f"  Set-Content -LiteralPath {_ps_quote(str(result_log))} -Value 'app-still-running'",
                "  exit 2",
                "}",
                f"$argLine = '/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG=\"' + {_ps_quote(str(inno_log))} + '\"'",
                f"$p = Start-Process -FilePath {_ps_quote(str(installer_path))} -ArgumentList $argLine -PassThru -Wait",
                "$code = $p.ExitCode",
                f"Set-Content -LiteralPath {_ps_quote(str(result_log))} -Value ([string]$code)",
                "if ($code -eq 0 -or $code -eq 3010) {",
                f"  Start-Process -FilePath {_ps_quote(str(launcher_path))} -WorkingDirectory {_ps_quote(str(launcher_path.parent))}",
                "}",
            ]
        )
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        powershell = (
            shutil.which("powershell.exe")
            or shutil.which("powershell")
            or "powershell.exe"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-EncodedCommand",
                encoded,
            ],
            cwd=str(work_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=flags,
        )

    def _installed_macos_app_path(self) -> Path:
        launcher_name = self._bundle_info.get("launcher")
        if not isinstance(launcher_name, str) or Path(launcher_name).name != launcher_name:
            raise RuntimeError("bundle launcher filename is missing or invalid")
        base = Path(self._base_dir or Path.cwd()).resolve()
        if (base / "launcher.conf").is_file():
            resources_dir = base
        elif (base.parent / "launcher.conf").is_file():
            resources_dir = base.parent
        else:
            raise RuntimeError("launcher.conf not found next to app resources")
        contents_dir = resources_dir.parent
        app_bundle = contents_dir.parent
        if (
            contents_dir.name != "Contents"
            or not app_bundle.name.endswith(".app")
            or not app_bundle.is_dir()
            or not (contents_dir / "Info.plist").is_file()
            or not (contents_dir / "MacOS" / launcher_name).is_file()
        ):
            raise RuntimeError(
                "in-place updates require a packaged macOS .app bundle layout"
            )
        if not os.access(app_bundle.parent, os.W_OK):
            raise RuntimeError(
                f"application directory is not writable: {app_bundle.parent}; "
                "move the .app to a writable location to enable in-place updates"
            )
        return app_bundle

    @staticmethod
    def _macos_bundle_identifier(app_bundle: Path) -> str:
        try:
            info = plistlib.loads((app_bundle / "Contents" / "Info.plist").read_bytes())
        except (OSError, plistlib.InvalidFileException) as exc:
            raise RuntimeError(f"could not read installed Info.plist: {exc}") from exc
        bundle_id = info.get("CFBundleIdentifier") if isinstance(info, dict) else None
        if not isinstance(bundle_id, str) or not bundle_id.strip():
            raise RuntimeError("installed app Info.plist is missing CFBundleIdentifier")
        return bundle_id.strip()

    def _launch_macos_update(
        self, zip_path: Path, target_app: Path, bundle_id: str
    ) -> None:
        if sys.platform != "darwin":
            raise RuntimeError("macos-app-zip updates are only supported on macOS")
        work_dir = Path(
            tempfile.mkdtemp(prefix=".pywing-mac-update-", dir=str(target_app.parent))
        )
        try:
            result_log = zip_path.parent / "install-result.log"
            install_log = zip_path.parent / "macos-install.log"
            result_log.unlink(missing_ok=True)
            script_path = work_dir / "install-macos.sh"
            script_path.write_text(_MACOS_INSTALL_SCRIPT, encoding="utf-8", newline="\n")
            script_path.chmod(0o755)
            subprocess.Popen(
                [
                    "/bin/sh",
                    str(script_path),
                    str(os.getpid()),
                    str(zip_path),
                    str(target_app),
                    str(work_dir),
                    bundle_id,
                    str(result_log),
                    str(install_log),
                ],
                cwd=str(work_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
            )
        except BaseException:
            shutil.rmtree(work_dir, ignore_errors=True)
            raise

    def _schedule_app_quit(self) -> None:
        timer = threading.Timer(0.6, self._quit_for_update)
        timer.daemon = True
        timer.start()

    def _quit_for_update(self) -> None:
        try:
            from pywing.window_api import get_window

            get_window().quit()
        except Exception:  # noqa: BLE001 — process may already be exiting
            pass

    # ------------------------------------------------------------------ preferences & skip

    def skip_version(self, version: str | None = None) -> dict[str, Any]:
        target = version or self._available_version or (
            (self._pending_manifest or {}).get("version")
        )
        if not target:
            return self._fail("no available version to skip")
        clean = normalize_version(target)
        self._save_prefs(skipped_version=clean)
        with self._lock:
            self._pending_manifest = None
            self._asset_url = None
        return self._set_status(
            state="idle", availableVersion=None, notes="", progress=None, error=None
        )

    def set_automatic_downloads(self, enabled: bool = True) -> dict[str, Any]:
        self._save_prefs(automatic_downloads=bool(enabled))
        return self._set_status()

    def set_automatic_checks(self, enabled: bool = True) -> dict[str, Any]:
        value = bool(enabled)
        self._save_prefs(automatic_checks=value)
        if not value:
            self._cancel_timer()
        elif not self._closed and not is_dev_session():
            self._schedule_auto_check(10.0)
        return self._set_status()

    # ------------------------------------------------------------------ timers & default window

    def _cancel_timer(self) -> None:
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def _schedule_auto_check(self, delay_seconds: float) -> None:
        with self._timer_lock:
            if self._closed:
                return
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(delay_seconds, self._auto_check_fire)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def _auto_check_fire(self) -> None:
        if self._closed or not self._automatic_checks_enabled() or is_dev_session():
            return
        snapshot = self.check(user_initiated=False)
        if snapshot.get("state") == "available" and self._can_install():
            if self._automatic_downloads_enabled():
                snapshot = self.download()
            try:
                self.open_window(auto_check=False)
            except Exception:  # noqa: BLE001 — headless/test windows may not exist
                pass
        if self._automatic_checks_enabled() and not self._closed:
            self._schedule_auto_check(self._interval_hours * 3600.0)

    def _use_native_window(self) -> bool:
        return sys.platform in {"win32", "darwin"}

    def open_window(self, auto_check: bool = True) -> int:
        from pywing.window_api import get_window

        check_flag = bool(auto_check)
        with self._ui_lock:
            existing = self._ui_window_id
        if existing:
            try:
                get_window().get_info(window=existing)
                get_window().focus(window=existing)
                if check_flag:
                    threading.Thread(
                        target=self.check,
                        kwargs={"user_initiated": True},
                        daemon=True,
                    ).start()
                return int(existing)
            except Exception:  # noqa: BLE001 — closed window; open a fresh one
                with self._ui_lock:
                    self._ui_window_id = None

        if self._use_native_window():
            from pywing.plugins.updater_native import UpdaterNativeController

            native_ctrl = UpdaterNativeController(self, theme=self._app_theme)
            new_id = int(
                get_window().open(
                    label="pywing-updater",
                    title=self._strings["title"],
                    width=496,
                    height=187,
                    resizable=False,
                    icon=self.icon,
                    content=native_ctrl.native_view(),
                )
            )
            with self._ui_lock:
                native_ctrl.window_id = new_id
                self._native_controller = native_ctrl
                self._ui_window_id = new_id
                self._last_fit = None
            native_ctrl.start_boot(auto_check=check_flag)
            try:
                boot_snapshot = self._public_state()
                self._push_native_state(boot_snapshot)
                self._maybe_fit_window(boot_snapshot)
            except Exception:  # noqa: BLE001 — initial fit is best-effort
                pass
            return new_id

        url = f"{UPDATER_WINDOW_URL}?autocheck={'1' if check_flag else '0'}"
        new_id = int(
            get_window().open(
                title=self._strings["title"],
                # Start near the compact status size and auto-fit once
                # info/check returns so a large release-notes window does
                # not flash and immediately shrink.
                width=496,
                height=187,
                url=url,
                resizable=False,
                icon=self.icon,
            )
        )
        with self._ui_lock:
            self._ui_window_id = new_id
        return new_id


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


_MACOS_INSTALL_SCRIPT = r"""#!/bin/sh
# Positional args: $1=app_pid $2=zip_path $3=target_app $4=work_dir $5=bundle_id $6=result_log $7=install_log
APP_PID="$1"
ZIP_PATH="$2"
TARGET_APP="$3"
WORK_DIR="$4"
BUNDLE_ID="$5"
RESULT_LOG="$6"
INSTALL_LOG="$7"
OPEN_BIN="${PYWING_UPDATE_OPEN_BIN:-/usr/bin/open}"

exec >>"$INSTALL_LOG" 2>&1
echo "[pywing-updater] starting macOS update at $(date -u +%Y-%m-%dT%H:%M:%SZ)"

write_result() {
  printf '%s\n' "$1" > "$RESULT_LOG"
}

fail_and_relaunch() {
  write_result "$1"
  if [ -d "$TARGET_APP" ]; then
    "$OPEN_BIN" "$TARGET_APP" || true
  fi
  rm -rf "$WORK_DIR"
  exit "$2"
}

is_app_running() {
  if ! kill -0 "$APP_PID" 2>/dev/null; then
    return 1
  fi
  proc_stat=$(/bin/ps -o stat= -p "$APP_PID" 2>/dev/null || true)
  case "$proc_stat" in
    *Z*) return 1 ;;
  esac
  return 0
}

MAX_TICKS="${PYWING_UPDATE_WAIT_TICKS:-600}"
i=0
while [ "$i" -lt "$MAX_TICKS" ]; do
  if ! is_app_running; then
    break
  fi
  sleep 0.1
  i=$((i + 1))
done
if is_app_running; then
  write_result "app-still-running"
  rm -rf "$WORK_DIR"
  exit 2
fi

EXTRACT_DIR="$WORK_DIR/extracted"
mkdir -p "$EXTRACT_DIR"
if ! /usr/bin/ditto -x -k "$ZIP_PATH" "$EXTRACT_DIR"; then
  fail_and_relaunch "extract-failed" 3
fi

NEW_APP=""
for candidate in "$EXTRACT_DIR"/*.app; do
  if [ -d "$candidate" ]; then
    if [ -n "$NEW_APP" ]; then
      fail_and_relaunch "multiple-apps-in-archive" 3
    fi
    NEW_APP="$candidate"
  fi
done
if [ -z "$NEW_APP" ]; then
  fail_and_relaunch "app-bundle-missing-in-archive" 3
fi

ACTUAL_BID=$(/usr/bin/plutil -extract CFBundleIdentifier raw -o - "$NEW_APP/Contents/Info.plist" 2>/dev/null || true)
if [ -z "$ACTUAL_BID" ] || [ "$ACTUAL_BID" != "$BUNDLE_ID" ]; then
  echo "[pywing-updater] bundle id mismatch: '$ACTUAL_BID' != '$BUNDLE_ID'"
  fail_and_relaunch "bundle-id-mismatch" 4
fi

if [ -d "$NEW_APP/Contents/_CodeSignature" ]; then
  if ! /usr/bin/codesign --verify --deep --strict "$NEW_APP"; then
    fail_and_relaunch "codesign-verification-failed" 5
  fi
fi

/usr/bin/xattr -dr com.apple.quarantine "$NEW_APP" 2>/dev/null || true

BACKUP_APP="$WORK_DIR/backup.app"
if ! mv "$TARGET_APP" "$BACKUP_APP"; then
  fail_and_relaunch "backup-move-failed" 6
fi
if ! mv "$NEW_APP" "$TARGET_APP"; then
  mv "$BACKUP_APP" "$TARGET_APP" || true
  fail_and_relaunch "install-move-failed" 7
fi

if "$OPEN_BIN" "$TARGET_APP"; then
  write_result "0"
  rm -rf "$WORK_DIR"
  exit 0
fi

mv "$TARGET_APP" "$WORK_DIR/failed-new.app" || true
if mv "$BACKUP_APP" "$TARGET_APP"; then
  fail_and_relaunch "relaunch-failed-restored" 8
fi
write_result "relaunch-failed"
exit 8
"""


def updater(
    *,
    public_key: str,
    url: str,
    channel: str = "stable",
    version: str | None = None,
    app_id: str | None = None,
    auto_check: bool = False,
    check_interval_hours: float = 24.0,
    timeout: float = 15.0,
    language: str = "auto",
    app_name: str | None = None,
    icon: str | None = None,
) -> UpdaterPlugin:
    """Create the official ``updater`` plugin (experimental)."""
    return UpdaterPlugin(
        public_key=public_key,
        url=url,
        channel=channel,
        version=version,
        app_id=app_id,
        auto_check=auto_check,
        check_interval_hours=check_interval_hours,
        timeout=timeout,
        language=language,
        app_name=app_name,
        icon=icon,
    )
