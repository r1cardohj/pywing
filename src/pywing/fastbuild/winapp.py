"""Windows executable resources and metadata helpers for fast builds."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pywing.project import FastBuildOptions, PywingProject

from .manifest import app_version


@dataclass(frozen=True)
class WindowsVersionInfo:
    product_name: str
    file_description: str
    company_name: str
    internal_name: str
    original_filename: str
    file_version: tuple[int, int, int, int]
    version_string: str


def numeric_version(raw: str | None) -> tuple[tuple[int, int, int, int], str]:
    text = (raw or "").strip()
    match = re.match(r"^(\d+(?:\.\d+){0,3})", text)
    if not match:
        return (0, 0, 0, 0), "0.0.0"
    parts = [int(part) for part in match.group(1).split(".")]
    padded = tuple((parts + [0, 0, 0, 0])[:4])
    return (
        (padded[0], padded[1], padded[2], padded[3]),
        ".".join(str(part) for part in padded[:3]),
    )


def resolve_publisher(project: PywingProject, options: FastBuildOptions) -> str:
    """Company/publisher for exe metadata and the installer."""
    if options.publisher:
        return options.publisher
    pyproject_path = project.root / "pyproject.toml"
    if pyproject_path.is_file():
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
        authors = (data.get("project") or {}).get("authors")
        if isinstance(authors, list):
            for author in authors:
                if isinstance(author, dict):
                    name = author.get("name")
                    if isinstance(name, str) and name.strip():
                        return name.strip()
    return project.title.strip() or project.name


def windows_version_info(
    project: PywingProject,
    options: FastBuildOptions,
    *,
    launcher_name: str,
) -> WindowsVersionInfo:
    version, version_string = numeric_version(app_version(project))
    title = project.title.strip() or project.name
    return WindowsVersionInfo(
        product_name=title,
        file_description=title,
        company_name=resolve_publisher(project, options),
        internal_name=project.name,
        original_filename=launcher_name,
        file_version=version,
        version_string=version_string,
    )


def default_windows_icon() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "icon.ico"


def validate_windows_icon(options: FastBuildOptions) -> Path | None:
    icon = options.icon
    if icon is None:
        return None
    if not icon.is_file():
        raise RuntimeError(f"[build].icon file not found: {icon}")
    if icon.suffix.lower() != ".ico":
        raise RuntimeError(
            "[build].icon must be a Windows .ico file for Windows bundles: "
            f"{icon}"
        )
    return icon


def _rc_string(value: str) -> str:
    cleaned = " ".join(value.splitlines())
    return (
        cleaned.replace("\\", "\\\\")
        .replace('"', '""')
        .replace("\0", "")
    )


def render_resource_script(
    info: WindowsVersionInfo, icon: Path | None = None
) -> str:
    """Render an MSVC ``.rc`` resource script for the launcher executable."""
    lines = [
        "#pragma code_page(65001)",
        "",
    ]
    if icon is not None:
        icon_path = _rc_string(str(icon.resolve()))
        lines.append(f'1 ICON "{icon_path}"')
    major, minor, patch, build = info.file_version
    lines.extend(
        [
            "1 VERSIONINFO",
            f"FILEVERSION {major},{minor},{patch},{build}",
            f"PRODUCTVERSION {major},{minor},{patch},{build}",
            "FILEFLAGSMASK 0x3fL",
            "FILEFLAGS 0x0L",
            "FILEOS 0x40004L",
            "FILETYPE 0x1L",
            "FILESUBTYPE 0x0L",
            "BEGIN",
            '    BLOCK "StringFileInfo"',
            "    BEGIN",
            '        BLOCK "040904B0"',
            "        BEGIN",
            f'            VALUE "CompanyName", "{_rc_string(info.company_name)}"',
            f'            VALUE "FileDescription", "{_rc_string(info.file_description)}"',
            f'            VALUE "FileVersion", "{_rc_string(info.version_string)}"',
            f'            VALUE "InternalName", "{_rc_string(info.internal_name)}"',
            f'            VALUE "OriginalFilename", "{_rc_string(info.original_filename)}"',
            f'            VALUE "ProductName", "{_rc_string(info.product_name)}"',
            f'            VALUE "ProductVersion", "{_rc_string(info.version_string)}"',
            "        END",
            "    END",
            '    BLOCK "VarFileInfo"',
            "    BEGIN",
            '        VALUE "Translation", 0x409, 1200',
            "    END",
            "END",
            "",
        ]
    )
    return "\n".join(lines)
