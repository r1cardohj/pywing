"""macOS notarization and ticket stapling for fast builds.

Archives or disk images are submitted with ``xcrun notarytool`` and tickets
are attached with ``xcrun stapler``. App bundles are archived for submission
and stapled before any distribution ZIP is created, while DMGs are signed,
notarized, and stapled directly.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pywing.project import FastBuildOptions

from .packager import create_zip
from .runtime import LogFn, say
from .signing import ADHOC_IDENTITY, SigningConfig

NOTARY_KEYCHAIN_PROFILE_ENV = "APPLE_KEYCHAIN_PROFILE"
NOTARY_APPLE_ID_ENV = "APPLE_ID"
NOTARY_TEAM_ID_ENV = "APPLE_TEAM_ID"
NOTARY_PASSWORD_ENV = "APPLE_APP_SPECIFIC_PASSWORD"


@dataclass(frozen=True)
class NotarizationConfig:
    enabled: bool = False
    keychain_profile: str | None = None
    apple_id: str | None = None
    team_id: str | None = None
    password: str | None = field(default=None, repr=False)


def resolve_notarization_config(
    options: FastBuildOptions,
    signing_config: SigningConfig,
    *,
    app_bundle: bool,
    no_sign: bool = False,
) -> NotarizationConfig:
    """Resolve effective notarization settings for an app-based build."""
    if not options.notarize or not app_bundle or no_sign:
        return NotarizationConfig()
    if not signing_config.enabled:
        raise RuntimeError(
            "[build].notarize requires code signing; enable [build].sign"
        )
    if signing_config.identity in (None, ADHOC_IDENTITY):
        raise RuntimeError(
            "[build].notarize requires a named Developer ID signing identity "
            "(set [build].signing_identity or APPLE_SIGNING_IDENTITY); "
            "ad-hoc signed apps cannot be notarized"
        )

    env_profile = os.environ.get(NOTARY_KEYCHAIN_PROFILE_ENV, "").strip()
    profile = env_profile or options.notarize_keychain_profile or ""
    if profile:
        return NotarizationConfig(enabled=True, keychain_profile=profile)

    apple_id = os.environ.get(NOTARY_APPLE_ID_ENV, "").strip()
    team_id = os.environ.get(NOTARY_TEAM_ID_ENV, "").strip()
    password = os.environ.get(NOTARY_PASSWORD_ENV, "").strip()
    if not apple_id or not team_id or not password:
        raise RuntimeError(
            "notarization credentials not configured: set "
            "[build].notarize_keychain_profile (or "
            f"{NOTARY_KEYCHAIN_PROFILE_ENV}), or export "
            f"{NOTARY_APPLE_ID_ENV}, {NOTARY_TEAM_ID_ENV}, and "
            f"{NOTARY_PASSWORD_ENV}"
        )
    return NotarizationConfig(
        enabled=True,
        apple_id=apple_id,
        team_id=team_id,
        password=password,
    )


def notarization_manifest_entry(
    config: NotarizationConfig, *, target: str | None = None
) -> dict[str, Any]:
    """Notarization metadata recorded in the build manifest before sealing."""
    if not config.enabled:
        return {"enabled": False, "credentials": None, "target": None}
    return {
        "enabled": True,
        "credentials": "keychain_profile" if config.keychain_profile else "apple_id",
        "target": target,
    }


def _redact_text(text: str, secret: str | None) -> str:
    if secret:
        return text.replace(secret, "***")
    return text


def _display_command(command: list[str], secret: str | None) -> str:
    return " ".join(
        "***" if secret and arg == secret else arg for arg in command
    )


def _run(
    command: list[str], *, action: str, secret: str | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(
            f"{action}: could not run {command[0]}: {exc}"
        ) from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        detail = _redact_text(detail, secret)
        message = (
            f"{action} failed with exit code {completed.returncode}: "
            f"{_display_command(command, secret)}"
        )
        if detail:
            message += f"\n{detail}"
        raise RuntimeError(message)
    return completed


def _credential_args(config: NotarizationConfig) -> list[str]:
    if config.keychain_profile:
        return ["--keychain-profile", config.keychain_profile]
    assert config.apple_id and config.team_id and config.password
    return [
        "--apple-id",
        config.apple_id,
        "--team-id",
        config.team_id,
        "--password",
        config.password,
    ]


def notarize_file(
    path: Path,
    config: NotarizationConfig,
    *,
    log: LogFn | None = None,
) -> str:
    """Submit a ZIP or DMG to Apple's notary service and wait for acceptance."""
    if not config.enabled:
        return ""
    command = [
        "xcrun",
        "notarytool",
        "submit",
        str(path),
        "--wait",
        "--output-format",
        "json",
        *_credential_args(config),
    ]
    say(log, f"[fast] submitting {path.name} for notarization")
    completed = _run(
        command,
        action=f"notarization failed for {path.name}",
        secret=config.password,
    )
    output = completed.stdout.strip()
    try:
        result = json.loads(output)
    except json.JSONDecodeError as exc:
        detail = _redact_text(output, config.password)
        raise RuntimeError(
            f"unexpected notarytool output for {path.name}: "
            f"{detail or 'empty output'}"
        ) from exc
    if not isinstance(result, dict):
        raise RuntimeError(
            f"unexpected notarytool output for {path.name}: expected a JSON object"
        )
    status = result.get("status")
    submission_id = result.get("id")
    if status != "Accepted":
        message = _redact_text(
            str(result.get("message") or "notarytool did not accept the submission"),
            config.password,
        )
        suffix = f" (submission id: {submission_id})" if submission_id else ""
        raise RuntimeError(
            f"notarization was not accepted for {path.name}: "
            f"status {status or 'unknown'}: {message}{suffix}"
        )
    if submission_id:
        say(log, f"[fast] notarization accepted: {submission_id}")
        return str(submission_id)
    say(log, "[fast] notarization accepted")
    return ""


def staple_artifact(path: Path, *, log: LogFn | None = None) -> None:
    """Attach the notarization ticket to a bundle or disk image and validate it."""
    say(log, f"[fast] stapling notarization ticket to {path.name}")
    _run(
        ["xcrun", "stapler", "staple", str(path)],
        action=f"failed to staple notarization ticket to {path.name}",
    )
    _run(
        ["xcrun", "stapler", "validate", str(path)],
        action=f"failed to validate stapled ticket for {path.name}",
    )
    say(log, "[fast] notarization ticket stapled and validated")


def notarize_macos_app(
    app_dir: Path,
    config: NotarizationConfig,
    *,
    work_dir: Path,
    log: LogFn | None = None,
) -> str:
    """Zip an app for notary submission, clean up the archive, and submit it."""
    if not config.enabled:
        return ""
    archive = work_dir / f"{app_dir.name}.zip"
    try:
        create_zip(app_dir, archive, log=None)
        return notarize_file(archive, config, log=log)
    finally:
        archive.unlink(missing_ok=True)
