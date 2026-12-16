"""macOS code signing for fast ``.app`` bundles.

The flow mirrors Tauri's macOS bundler: remove extended attributes, sign nested
Mach-O binaries inside-out, then sign the ``.app`` bundle and verify it.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pywing.project import FastBuildOptions

from .runtime import LogFn, say

ADHOC_IDENTITY = "-"
SIGNING_IDENTITY_ENV = "APPLE_SIGNING_IDENTITY"

_MACHO_MAGICS = frozenset(
    {
        b"\xfe\xed\xfa\xce",
        b"\xce\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xcf\xfa\xed\xfe",
        b"\xca\xfe\xba\xbe",
        b"\xbe\xba\xfe\xca",
        b"\xca\xfe\xba\xbf",
        b"\xbf\xba\xfe\xca",
    }
)


@dataclass(frozen=True)
class SigningConfig:
    enabled: bool = False
    identity: str | None = None
    hardened_runtime: bool = False
    entitlements: Path | None = None


def resolve_signing_config(
    options: FastBuildOptions,
    *,
    app_bundle: bool,
    no_sign: bool = False,
) -> SigningConfig:
    """Resolve effective signing settings for an ``.app`` build.

    ``APPLE_SIGNING_IDENTITY`` overrides ``[build].signing_identity``. Without
    an explicit identity, builds are ad-hoc signed with ``-`` so local bundles
    stay self-consistent. Hardened runtime defaults to enabled for named
    identities and disabled for ad-hoc signing (ad-hoc processes have no shared
    team ID, which breaks library validation for Python extensions).
    """
    if not app_bundle or no_sign or not options.sign:
        return SigningConfig()
    env_identity = os.environ.get(SIGNING_IDENTITY_ENV, "").strip()
    identity = env_identity or options.signing_identity or ADHOC_IDENTITY
    hardened_runtime = (
        options.hardened_runtime
        if options.hardened_runtime is not None
        else identity != ADHOC_IDENTITY
    )
    entitlements = options.entitlements
    if entitlements is not None:
        entitlements = entitlements.resolve()
        if not entitlements.is_file():
            raise RuntimeError(
                f"[build].entitlements file not found: {entitlements}"
            )
    return SigningConfig(
        enabled=True,
        identity=identity,
        hardened_runtime=hardened_runtime,
        entitlements=entitlements,
    )


def signing_manifest_entry(
    config: SigningConfig, *, project_root: Path | None = None
) -> dict[str, Any]:
    """Signing metadata recorded in the build manifest before sealing."""
    if not config.enabled:
        return {
            "enabled": False,
            "identity": None,
            "ad_hoc": False,
            "hardened_runtime": False,
            "entitlements": None,
        }
    entitlements: str | None = None
    if config.entitlements is not None:
        if project_root is not None:
            try:
                entitlements = config.entitlements.resolve().relative_to(
                    project_root.resolve()
                ).as_posix()
            except ValueError:
                entitlements = str(config.entitlements)
        else:
            entitlements = str(config.entitlements)
    return {
        "enabled": True,
        "identity": config.identity,
        "ad_hoc": config.identity == ADHOC_IDENTITY,
        "hardened_runtime": config.hardened_runtime,
        "entitlements": entitlements,
    }


def is_macho(path: Path) -> bool:
    """Return whether ``path`` starts with a Mach-O or universal binary magic."""
    try:
        with path.open("rb") as handle:
            header = handle.read(4)
    except OSError:
        return False
    return header in _MACHO_MAGICS


def _main_executable(app_dir: Path) -> Path | None:
    plist_path = app_dir / "Contents" / "Info.plist"
    try:
        info = plistlib.loads(plist_path.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    name = info.get("CFBundleExecutable") if isinstance(info, dict) else None
    if not isinstance(name, str) or not name:
        return None
    return (app_dir / "Contents" / "MacOS" / name).resolve()


def find_signable_binaries(app_dir: Path) -> list[Path]:
    """Find nested Mach-O binaries, deepest first; exclude the bundle main exe."""
    main_executable = _main_executable(app_dir)
    targets: list[Path] = []
    for path in app_dir.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if main_executable is not None and resolved == main_executable:
            continue
        if is_macho(path):
            targets.append(path)
    targets.sort(
        key=lambda item: (
            -len(item.relative_to(app_dir).parts),
            item.as_posix(),
        )
    )
    return targets


def _run(
    command: list[str], *, action: str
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
        message = (
            f"{action} failed with exit code {completed.returncode}: "
            f"{' '.join(command)}"
        )
        if detail:
            message += f"\n{detail}"
        raise RuntimeError(message)
    return completed


def _remove_extra_attributes(app_dir: Path) -> None:
    # QA1940: resource forks / Finder info can make codesign fail.
    _run(
        ["xattr", "-cr", str(app_dir)],
        action="failed to remove extended attributes",
    )


def _codesign_command(target: Path, config: SigningConfig) -> list[str]:
    assert config.identity is not None
    command = ["codesign", "--force", "--sign", config.identity]
    if config.hardened_runtime:
        command.extend(["--options", "runtime"])
    if config.entitlements is not None:
        command.extend(["--entitlements", str(config.entitlements)])
    command.append(str(target))
    return command


def verify_macos_app(app_dir: Path) -> None:
    """Verify the bundle and all nested code with ``codesign``."""
    _run(
        [
            "codesign",
            "--verify",
            "--deep",
            "--strict",
            "--verbose=2",
            str(app_dir),
        ],
        action=f"code signature verification failed for {app_dir}",
    )


def sign_disk_image(
    dmg_path: Path, config: SigningConfig, *, log: LogFn | None = None
) -> bool:
    """Sign a DMG with a named identity; skip ad-hoc DMG signing like Tauri."""
    if not config.enabled or config.identity in (None, ADHOC_IDENTITY):
        return False
    assert config.identity is not None
    command = ["codesign", "--force", "--sign", config.identity]
    if config.entitlements is not None:
        command.extend(["--entitlements", str(config.entitlements)])
    command.append(str(dmg_path))
    say(log, f"[fast] signing disk image {dmg_path.name} with {config.identity}")
    _run(command, action=f"failed to sign disk image {dmg_path.name}")
    return True


def sign_macos_app(
    app_dir: Path, config: SigningConfig, *, log: LogFn | None = None
) -> int:
    """Sign nested binaries and the app bundle; return signed target count."""
    if not config.enabled:
        say(log, "[fast] skipping code signing")
        return 0
    assert config.identity is not None
    nested = find_signable_binaries(app_dir)
    label = "ad-hoc" if config.identity == ADHOC_IDENTITY else config.identity
    details: list[str] = []
    if config.hardened_runtime:
        details.append("hardened runtime")
    if config.entitlements is not None:
        details.append("entitlements")
    suffix = f" ({', '.join(details)})" if details else ""
    say(log, f"[fast] signing {len(nested) + 1} target(s) with {label}{suffix}")
    _remove_extra_attributes(app_dir)
    for target in nested:
        _run(
            _codesign_command(target, config),
            action=(
                "failed to sign "
                f"{target.relative_to(app_dir).as_posix()}"
            ),
        )
    _run(
        _codesign_command(app_dir, config),
        action=f"failed to sign app bundle {app_dir}",
    )
    verify_macos_app(app_dir)
    say(log, "[fast] code signature verified")
    return len(nested) + 1
