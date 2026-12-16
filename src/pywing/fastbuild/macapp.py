"""macOS ``.app`` bundle metadata helpers for fast builds."""

from __future__ import annotations

import plistlib
import re
import shutil
from pathlib import Path

from pywing.project import FastBuildOptions, PywingProject

from .manifest import app_version

MINIMUM_SYSTEM_VERSION = "11.0"
ICON_FILENAME = "AppIcon.icns"


def _bundle_identifier(project: PywingProject) -> str:
    if project.bundle_id:
        return project.bundle_id
    safe = re.sub(r"[^A-Za-z0-9.-]+", "-", project.name).strip("-.") or "app"
    return f"com.pywing.{safe}"


def _bundle_version(project: PywingProject) -> str:
    raw = (app_version(project) or "").strip()
    match = re.match(r"^(\d+(?:\.\d+){0,2})", raw)
    if match:
        return match.group(1)
    return "0.0.0"


def install_icon(
    project: PywingProject, options: FastBuildOptions, resources_dir: Path
) -> str | None:
    icon = options.icon
    if icon is None:
        return None
    if not icon.is_file():
        raise RuntimeError(f"[build].icon file not found: {icon}")
    if icon.suffix.lower() != ".icns":
        raise RuntimeError(
            f"[build].icon must be a macOS .icns file for .app bundles: {icon}"
        )
    shutil.copy2(icon, resources_dir / ICON_FILENAME)
    return ICON_FILENAME


def write_app_metadata(
    contents_dir: Path,
    project: PywingProject,
    *,
    executable: str,
    icon_file: str | None = None,
) -> Path:
    """Write ``Contents/Info.plist`` and ``Contents/PkgInfo``."""
    version = _bundle_version(project)
    info: dict[str, object] = {
        "CFBundleDevelopmentRegion": "en",
        "CFBundleDisplayName": project.title,
        "CFBundleExecutable": executable,
        "CFBundleIdentifier": _bundle_identifier(project),
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": project.name,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": MINIMUM_SYSTEM_VERSION,
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
    }
    if icon_file:
        info["CFBundleIconFile"] = icon_file
    contents_dir.mkdir(parents=True, exist_ok=True)
    plist_path = contents_dir / "Info.plist"
    plist_path.write_bytes(
        plistlib.dumps(info, fmt=plistlib.FMT_XML, sort_keys=False)
    )
    (contents_dir / "PkgInfo").write_text("APPL????", encoding="ascii")
    return plist_path
