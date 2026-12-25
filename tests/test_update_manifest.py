from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from pywing.cli import main
from pywing.update_manifest import (
    MANIFEST_SCHEMA_VERSION,
    UpdateManifestError,
    app_version_from_pyproject,
    canonical_bytes,
    compare_versions,
    decode_private_key,
    decode_public_key,
    feed_filename,
    generate_keypair,
    is_newer_version,
    normalize_version,
    public_key_for_private,
    sha256_file,
    sign_manifest,
    validate_feed_url,
    verify_manifest,
)


def _payload(**overrides):
    base = {
        "schema": MANIFEST_SCHEMA_VERSION,
        "app_id": "com.pywing.demo",
        "channel": "stable",
        "platform": "windows",
        "arch": "x64",
        "version": "1.2.3",
        "published_at": "2026-12-25T00:00:00Z",
        "kind": "inno-installer",
        "url": "demo-setup.exe",
        "size": 12345,
        "sha256": "a" * 64,
    }
    base.update(overrides)
    return base


def test_keypair_generation_and_encoding_validation() -> None:
    priv, pub = generate_keypair()
    assert len(decode_private_key(priv)) == 32
    assert len(decode_public_key(pub)) == 32
    assert public_key_for_private(priv) == pub
    assert priv != pub

    for bad in ("", "not-base64!!!", "aGVsbG8=", 123, None):
        with pytest.raises(ValueError):
            decode_public_key(bad)
        with pytest.raises(ValueError):
            decode_private_key(bad)


def test_sign_and_verify_manifest_roundtrip_and_pretty_json() -> None:
    priv, pub = generate_keypair()
    signed = sign_manifest(_payload(), priv)
    assert signed["signature"] != pub
    # Formatting whitespace must not affect canonical signature verification.
    reparsed = json.loads(json.dumps(signed, indent=2))
    assert verify_manifest(reparsed, pub) == reparsed

    verified = verify_manifest(
        signed,
        pub,
        expected_app_id="com.pywing.demo",
        expected_channel="stable",
        expected_platform="windows",
        expected_arch="x64",
    )
    assert verified["version"] == "1.2.3"


@pytest.mark.parametrize(
    "override",
    [
        {"version": "9.9.9"},
        {"app_id": "com.attacker.other"},
        {"channel": "beta"},
        {"platform": "macos"},
        {"arch": "arm64"},
        {"url": "other.exe"},
        {"size": 99999},
        {"sha256": "b" * 64},
        {"extra_unverified_field": "x"},
    ],
)
def test_tampered_manifest_rejected(override: dict) -> None:
    priv, pub = generate_keypair()
    signed = sign_manifest(_payload(), priv)
    signed.update(override)
    with pytest.raises(UpdateManifestError, match="signature verification failed"):
        verify_manifest(signed, pub)


def test_wrong_key_missing_fields_and_schema_rejected() -> None:
    priv, pub = generate_keypair()
    _priv2, pub2 = generate_keypair()
    signed = sign_manifest(_payload(), priv)
    with pytest.raises(UpdateManifestError):
        verify_manifest(signed, pub2)

    missing = dict(signed)
    missing.pop("sha256")
    with pytest.raises(UpdateManifestError, match="missing field"):
        verify_manifest(missing, pub)

    bad_schema = sign_manifest(_payload(schema=2), priv)
    with pytest.raises(UpdateManifestError, match="schema"):
        verify_manifest(bad_schema, pub)


@pytest.mark.parametrize(
    "bad_fields,match",
    [
        ({"kind": "unknown-kind"}, "kind"),
        ({"size": 0}, "size"),
        ({"size": True}, "size"),
        ({"sha256": "A" * 64}, "sha256"),
        ({"version": "not a version"}, "PEP 440"),
        ({"url": "../evil.exe"}, "url"),
        ({"url": "file:///tmp/evil.exe"}, "url"),
        ({"url": "http://evil.example.com/a.exe"}, "url"),
    ],
)
def test_signed_but_semantically_invalid_manifest_rejected(bad_fields, match) -> None:
    priv, pub = generate_keypair()
    signed = sign_manifest(_payload(**bad_fields), priv)
    with pytest.raises(UpdateManifestError, match=match):
        verify_manifest(signed, pub)


def test_signed_manifest_urls_and_expected_identity_pins() -> None:
    priv, pub = generate_keypair()
    signed = sign_manifest(_payload(url="https://example.com/releases/demo.exe"), priv)
    assert verify_manifest(signed, pub)["url"].startswith("https://")

    loopback = sign_manifest(_payload(url="http://127.0.0.1:8080/demo.exe"), priv)
    assert verify_manifest(loopback, pub)["url"].startswith("http://127.0.0.1")

    with pytest.raises(UpdateManifestError, match="does not match expected"):
        verify_manifest(signed, pub, expected_app_id="other-app")


def test_canonical_json_rejects_non_finite_numbers() -> None:
    with pytest.raises(UpdateManifestError, match="canonical JSON"):
        canonical_bytes({"x": float("nan")})


def test_version_helpers_use_pep440() -> None:
    assert normalize_version("1.0") == "1.0"
    assert compare_versions("1.2.10", "1.2.9") == 1
    assert compare_versions("0.2.0rc1", "0.2.0") == -1
    assert compare_versions("0.1.1", "0.1.1") == 0
    assert is_newer_version("0.2.0", "0.1.9") is True
    assert is_newer_version("0.2.0rc1", "0.2.0") is False
    with pytest.raises(UpdateManifestError):
        compare_versions("bad", "0.1.0")


def test_feed_url_and_filename_validation() -> None:
    assert validate_feed_url("https://example.com/feed/") == "https://example.com/feed/"
    assert validate_feed_url("http://localhost:8080/feed") == "http://localhost:8080/feed/"
    for bad in (
        "http://example.com/feed",
        "ftp://example.com/feed",
        "https://user:pw@example.com/feed",
        "https://example.com/feed?token=x",
        "",
    ):
        with pytest.raises(ValueError):
            validate_feed_url(bad)
    assert feed_filename("windows", "x64") == "update-windows-x64.json"
    with pytest.raises(ValueError):
        feed_filename("../win", "x64")


def test_pyproject_version_and_file_hash_helpers(tmp_path: Path) -> None:
    assert app_version_from_pyproject(tmp_path) is None
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.3.0"\n', encoding="utf-8")
    assert app_version_from_pyproject(tmp_path) == "0.3.0"
    artifact = tmp_path / "demo-setup.exe"
    artifact.write_bytes(b"hello")
    digest, size = sha256_file(artifact)
    assert size == 5 and digest == hashlib_sha256_hex(b"hello")


def hashlib_sha256_hex(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def test_update_keygen_cli_writes_keys_and_refuses_overwrite(tmp_path: Path) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "keys"
    result = runner.invoke(main, ["update-keygen", "--out-dir", str(out_dir)])
    assert result.exit_code == 0, result.output

    priv_file = out_dir / "pywing-update.key"
    pub_file = out_dir / "pywing-update.pub"
    assert priv_file.is_file() and pub_file.is_file()
    priv = priv_file.read_text(encoding="utf-8").strip()
    pub = pub_file.read_text(encoding="utf-8").strip()
    assert pub in result.output
    assert priv not in result.output  # never echo secret to terminal/logs
    assert public_key_for_private(priv) == pub

    again = runner.invoke(main, ["update-keygen", "--out-dir", str(out_dir)])
    assert again.exit_code != 0
    assert "refusing to overwrite" in again.output

    forced = runner.invoke(
        main, ["update-keygen", "--out-dir", str(out_dir), "--force"]
    )
    assert forced.exit_code == 0, forced.output
    assert priv_file.read_text(encoding="utf-8").strip() != priv
