"""Ed25519 signing and canonical verification for pywing update manifests.

Pure stdlib config helpers live at module scope; ``cryptography`` is imported
lazily only when signing, key generation or signature verification runs, so
apps that do not enable the ``updater`` plugin never need it at runtime.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from packaging.version import InvalidVersion, Version

MANIFEST_SCHEMA_VERSION = 1
_DOMAIN_PREFIX = b"pywing-update-manifest-v1\n"
_KEY_B64_RE = re.compile(r"^[A-Za-z0-9+/]{43}=$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TOKEN_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_CHANNEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SUPPORTED_UPDATE_KINDS = frozenset({"inno-installer", "macos-app-zip"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_REQUIRED_FIELDS = (
    "schema",
    "app_id",
    "channel",
    "platform",
    "arch",
    "version",
    "published_at",
    "kind",
    "url",
    "size",
    "sha256",
    "signature",
)


class UpdateManifestError(ValueError):
    """An update manifest or signature failed validation."""


def _b64_encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64_decode_key(text: Any, label: str) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{label} must be a non-empty base64 string")
    cleaned = text.strip()
    try:
        raw = base64.b64decode(cleaned.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise ValueError(f"{label} must be valid base64") from exc
    if len(raw) != 32 or not _KEY_B64_RE.match(cleaned):
        raise ValueError(f"{label} must be base64 for exactly 32 bytes")
    return raw


def decode_public_key(text: Any) -> bytes:
    return _b64_decode_key(text, "public_key")


def decode_private_key(text: Any) -> bytes:
    return _b64_decode_key(text, "private key")


def encode_public_key(raw: bytes) -> str:
    if len(raw) != 32:
        raise ValueError("raw public key must be 32 bytes")
    return _b64_encode(raw)


def encode_private_key(raw: bytes) -> str:
    if len(raw) != 32:
        raise ValueError("raw private key seed must be 32 bytes")
    return _b64_encode(raw)


def _require_cryptography() -> None:
    try:
        import cryptography  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "update signing and verification require pywing[updater]; "
            'install it with pip install "pywing[updater]"'
        ) from exc


def generate_keypair() -> tuple[str, str]:
    """Return ``(private_key_base64, public_key_base64)`` for Ed25519."""
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
    )

    key = Ed25519PrivateKey.generate()
    seed = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return encode_private_key(seed), encode_public_key(pub)


def public_key_for_private(private_key_b64: str) -> str:
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    seed = decode_private_key(private_key_b64)
    key = Ed25519PrivateKey.from_private_bytes(seed)
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return encode_public_key(raw)


def canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    unsigned = {k: v for k, v in payload.items() if k != "signature"}
    try:
        body = json.dumps(
            unsigned,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise UpdateManifestError(f"manifest payload is not canonical JSON: {exc}") from exc
    return _DOMAIN_PREFIX + body


def sign_manifest(
    payload: Mapping[str, Any], private_key_b64: str
) -> dict[str, Any]:
    _require_cryptography()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    seed = decode_private_key(private_key_b64)
    key = Ed25519PrivateKey.from_private_bytes(seed)
    unsigned = {k: v for k, v in payload.items() if k != "signature"}
    signature = key.sign(canonical_bytes(unsigned))
    signed = dict(unsigned)
    signed["signature"] = _b64_encode(signature)
    return signed


def _decode_signature(text: Any) -> bytes:
    if not isinstance(text, str) or not text.strip():
        raise UpdateManifestError("manifest signature must be a base64 string")
    try:
        raw = base64.b64decode(text.strip().encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise UpdateManifestError("manifest signature is not valid base64") from exc
    if len(raw) != 64:
        raise UpdateManifestError("manifest signature must be 64 bytes")
    return raw


def verify_manifest(
    manifest: Mapping[str, Any],
    public_key_b64: str,
    *,
    expected_app_id: str | None = None,
    expected_channel: str | None = None,
    expected_platform: str | None = None,
    expected_arch: str | None = None,
) -> dict[str, Any]:
    """Verify signature and schema; return a verified dict copy.

    Signature verification runs before semantic field checks so callers never
    act on untrusted manifest values. Optional identity arguments pin the
    manifest to the app's expected product/channel/platform/arch.
    """
    if not isinstance(manifest, Mapping):
        raise UpdateManifestError("update manifest must be a JSON object")
    for key in _REQUIRED_FIELDS:
        if key not in manifest:
            raise UpdateManifestError(f"update manifest missing field {key!r}")

    _require_cryptography()
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        pub_raw = decode_public_key(public_key_b64)
        pub_key = Ed25519PublicKey.from_public_bytes(pub_raw)
        body = canonical_bytes(manifest)
        signature = _decode_signature(manifest["signature"])
        pub_key.verify(signature, body)
    except InvalidSignature as exc:
        raise UpdateManifestError("update manifest signature verification failed") from exc
    except UpdateManifestError:
        raise
    except ValueError as exc:
        raise UpdateManifestError(f"invalid public key or signature input: {exc}") from exc

    schema = manifest["schema"]
    if type(schema) is not int or schema != MANIFEST_SCHEMA_VERSION:
        raise UpdateManifestError(f"unsupported update manifest schema: {schema!r}")

    for field in ("app_id", "channel", "platform", "arch", "published_at"):
        value = manifest[field]
        if not isinstance(value, str) or not value.strip():
            raise UpdateManifestError(f"manifest field {field!r} must be a non-empty string")

    expected_pairs = (
        ("app_id", expected_app_id),
        ("channel", expected_channel),
        ("platform", expected_platform),
        ("arch", expected_arch),
    )
    for field, expected in expected_pairs:
        if expected is not None and manifest[field] != expected:
            raise UpdateManifestError(
                f"manifest {field} {manifest[field]!r} does not match expected {expected!r}"
            )

    kind = manifest["kind"]
    if kind not in SUPPORTED_UPDATE_KINDS:
        raise UpdateManifestError(f"unsupported update artifact kind: {kind!r}")

    version = manifest["version"]
    if not isinstance(version, str):
        raise UpdateManifestError("manifest version must be a string")
    try:
        Version(version)
    except InvalidVersion as exc:
        raise UpdateManifestError(f"manifest version is not PEP 440: {version!r}") from exc

    size = manifest["size"]
    if type(size) is not int or size <= 0:
        raise UpdateManifestError("manifest size must be a positive integer")

    sha = manifest["sha256"]
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        raise UpdateManifestError("manifest sha256 must be 64 lowercase hex characters")

    url = manifest["url"]
    if not isinstance(url, str) or not _valid_asset_url(url):
        raise UpdateManifestError(f"manifest url is unsafe or invalid: {url!r}")

    if "notes" in manifest and not isinstance(manifest["notes"], str):
        raise UpdateManifestError("manifest notes must be a string when present")

    return dict(manifest)


def _valid_asset_url(url: str) -> bool:
    if not url or any(ch in url for ch in ("\\", "\x00", "\r", "\n")):
        return False
    parsed = urlparse(url)
    if not parsed.scheme:
        # Relative asset name: same directory as the manifest, no traversal.
        return url not in {".", ".."} and "/" not in url and not parsed.query and not parsed.fragment
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return False
    if parsed.scheme == "http" and (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        return False
    return True


def compare_versions(a: str, b: str) -> int:
    try:
        va, vb = Version(a), Version(b)
    except InvalidVersion as exc:
        raise UpdateManifestError(f"invalid version for comparison: {exc}") from exc
    return -1 if va < vb else (1 if va > vb else 0)


def is_newer_version(candidate: str, current: str) -> bool:
    return compare_versions(candidate, current) > 0


def normalize_version(value: str) -> str:
    try:
        return str(Version(value))
    except InvalidVersion as exc:
        raise UpdateManifestError(f"invalid PEP 440 version {value!r}") from exc


def validate_channel(channel: str) -> str:
    if not isinstance(channel, str) or not _CHANNEL_RE.match(channel.strip()):
        raise ValueError("channel must match [A-Za-z0-9][A-Za-z0-9._-]*")
    return channel.strip()


def validate_feed_url(raw: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("updater url must be a non-empty URL string")
    text = raw.strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("updater url must be an http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("updater url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("updater url must not contain a query or fragment")
    if parsed.scheme == "http" and (parsed.hostname or "").lower() not in LOOPBACK_HOSTS:
        raise ValueError("updater url must use https (http is allowed only for loopback hosts)")
    return text.rstrip("/") + "/"


def default_app_id(name: str, bundle_id: str | None = None) -> str:
    if isinstance(bundle_id, str) and bundle_id.strip():
        return bundle_id.strip()
    safe = re.sub(r"[^A-Za-z0-9.-]+", "-", name).strip("-.") or "app"
    return f"com.pywing.{safe}"


def update_platform_tokens() -> tuple[str, str]:
    import platform
    import sys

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


def validate_download_url(url: str) -> str:
    if not isinstance(url, str) or not _valid_asset_url(url):
        raise UpdateManifestError("update download URL is not an allowed https or loopback http URL")
    return url


def resolve_update_url(base_url: str, relative_or_absolute: str) -> str:
    """Join a manifest/asset reference and re-validate transport and safety."""
    resolved = urljoin(base_url, relative_or_absolute)
    return validate_download_url(resolved)


def feed_filename(platform: str, arch: str) -> str:
    for label, token in (("platform", platform), ("arch", arch)):
        if not isinstance(token, str) or not _TOKEN_RE.match(token):
            raise ValueError(f"invalid update {label} token: {token!r}")
    return f"update-{platform}-{arch}.json"


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def app_version_from_pyproject(root: Path) -> str | None:
    path = root / "pyproject.toml"
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    version = project.get("version")
    return str(version) if version else None
