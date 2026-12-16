"""Create outer macOS artifacts (DMG and ZIP) for fast ``.app`` bundles."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .runtime import LogFn, say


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


def create_zip(
    app_dir: Path, output_path: Path, *, log: LogFn | None = None
) -> Path:
    """Archive an ``.app`` with ``ditto``, preserving signatures and symlinks."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    say(log, f"[fast] creating zip: {output_path.name}")
    _run(
        [
            "ditto",
            "-c",
            "-k",
            "--keepParent",
            "--sequesterRsrc",
            str(app_dir),
            str(output_path),
        ],
        action=f"failed to create zip archive {output_path.name}",
    )
    return output_path


def create_dmg(
    app_dir: Path,
    output_path: Path,
    *,
    volume_name: str,
    staging_dir: Path,
    log: LogFn | None = None,
) -> Path:
    """Create a compressed DMG containing the app and an Applications link."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True)
    try:
        shutil.copytree(app_dir, staging_dir / app_dir.name, symlinks=True)
        os.symlink("/Applications", staging_dir / "Applications")
        say(log, f"[fast] creating dmg: {output_path.name}")
        _run(
            [
                "hdiutil",
                "create",
                "-volname",
                volume_name,
                "-srcfolder",
                str(staging_dir),
                "-ov",
                "-fs",
                "HFS+",
                "-format",
                "UDZO",
                str(output_path),
            ],
            action=f"failed to create dmg {output_path.name}",
        )
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)
    return output_path
