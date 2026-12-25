"""Create Inno Setup installers for Windows fast directory bundles."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Mapping

from pywing.project import FastBuildOptions, PywingProject

from .manifest import app_version
from .runtime import LogFn, say
from .winapp import numeric_version

ISCC_ENV_VARS = ("ISCC", "INNO_SETUP_ISCC")
_INNO_NAMESPACE = uuid.UUID("6f6b7f2e-2f4e-4d5a-9e3a-0c1f0a4b7d11")


def _inno_string(value: str) -> str:
    cleaned = " ".join(value.splitlines())
    return cleaned.replace('"', '""').replace("{", "{{")


def _quoted(value: str) -> str:
    return f'"{_inno_string(value)}"'


def default_bundle_id(project: PywingProject) -> str:
    if project.bundle_id:
        return project.bundle_id
    safe = re.sub(r"[^A-Za-z0-9.-]+", "-", project.name).strip("-.") or "app"
    return f"com.pywing.{safe}"


_default_bundle_id = default_bundle_id


def _iscc_candidates(env: Mapping[str, str]) -> list[Path]:
    candidates: list[Path] = []
    for name in ISCC_ENV_VARS:
        raw = env.get(name, "").strip()
        if raw:
            candidates.append(Path(raw).expanduser())
    local_appdata = env.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(
            Path(local_appdata) / "Programs" / "Inno Setup 6" / "ISCC.exe"
        )
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        base = env.get(key)
        if base:
            candidates.append(Path(base) / "Inno Setup 6" / "ISCC.exe")
    return candidates


def resolve_iscc(env: Mapping[str, str] | None = None) -> Path:
    """Locate Inno Setup's command-line compiler."""
    environments = os.environ if env is None else env
    for candidate in _iscc_candidates(environments):
        if candidate.is_file():
            return candidate.resolve()
    path = environments.get("PATH")
    for name in ("ISCC.exe", "iscc", "ISCC"):
        found = shutil.which(name, path=path)
        if found:
            return Path(found).resolve()
    raise RuntimeError(
        "Inno Setup compiler (ISCC.exe) not found. Install Inno Setup 6 and "
        "make sure ISCC.exe is on PATH, or set the ISCC environment variable."
    )


def render_inno_script(
    *,
    project: PywingProject,
    options: FastBuildOptions,
    launcher_name: str,
    icon: Path | None,
    publisher: str,
    bundle_dir: Path,
    output_dir: Path,
    output_base: str,
) -> str:
    """Render the Inno Setup ``.iss`` script for a directory bundle."""
    title = project.title.strip() or project.name
    version_raw = app_version(project) or "0.0.0"
    version_tuple, version_string = numeric_version(version_raw)
    version_dotted = ".".join(str(part) for part in version_tuple)
    app_id = uuid.uuid5(_INNO_NAMESPACE, _default_bundle_id(project))
    launcher = _inno_string(launcher_name)
    setup_lines = [
        "[Setup]",
        "AppId={{" + str(app_id) + "}",
        f"AppName={_quoted(title)}",
        f"AppVersion={_quoted(version_string)}",
        f"AppVerName={_quoted(f'{title} {version_string}')}",
        f"AppPublisher={_quoted(publisher)}",
        f'DefaultDirName="{{autopf}}\\{_inno_string(title)}"',
        f"DefaultGroupName={_quoted(title)}",
        "DisableProgramGroupPage=yes",
        "PrivilegesRequired=lowest",
        f"OutputDir={_quoted(str(output_dir.resolve()))}",
        f"OutputBaseFilename={_quoted(output_base)}",
        f'UninstallDisplayIcon="{{app}}\\{launcher}"',
        "Compression=lzma2/ultra64",
        "SolidCompression=yes",
        "WizardStyle=modern",
        "ArchitecturesAllowed=x64compatible",
        "ArchitecturesInstallIn64BitMode=x64compatible",
        f"VersionInfoVersion={version_dotted}",
        f"VersionInfoProductName={_quoted(title)}",
        f"VersionInfoProductVersion={_quoted(version_string)}",
        f"VersionInfoCompany={_quoted(publisher)}",
        f"VersionInfoDescription={_quoted(title)}",
    ]
    if icon is not None:
        setup_lines.append(f"SetupIconFile={_quoted(str(icon.resolve()))}")
    start_menu = (
        "{autoprograms}\\" + _inno_string(title) + "\\" + _inno_string(title)
    )
    desktop = "{autodesktop}\\" + _inno_string(title)
    lines = [
        *setup_lines,
        "",
        "[Languages]",
        'Name: "english"; MessagesFile: "compiler:Default.isl"',
        "",
        "[Tasks]",
        'Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; '
        'GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked',
        "",
        "[Files]",
        f"Source: {_quoted(str(bundle_dir.resolve()) + os.sep + '*')}; "
        'DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs',
        "",
        "[Icons]",
        f'Name: "{start_menu}"; Filename: "{{app}}\\{launcher}"; '
        'WorkingDir: "{app}"',
        f'Name: "{desktop}"; Filename: "{{app}}\\{launcher}"; '
        'WorkingDir: "{app}"; Tasks: desktopicon',
        "",
        "[Run]",
        f'Filename: "{{app}}\\{launcher}"; '
        f'Description: "{_inno_string("Launch " + title)}"; '
        "Flags: nowait postinstall skipifsilent",
        "",
    ]
    return "\n".join(lines)


def create_inno_installer(
    bundle_dir: Path,
    output_path: Path,
    *,
    project: PywingProject,
    options: FastBuildOptions,
    launcher_name: str,
    icon: Path | None,
    publisher: str,
    log: LogFn | None = None,
) -> Path:
    """Compile an Inno Setup installer from *bundle_dir* into *output_path*."""
    iscc = resolve_iscc()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()
    base = output_path.name
    if base.lower().endswith(".exe"):
        base = base[:-4]
    script = render_inno_script(
        project=project,
        options=options,
        launcher_name=launcher_name,
        icon=icon,
        publisher=publisher,
        bundle_dir=bundle_dir,
        output_dir=output_path.parent,
        output_base=base,
    )
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8-sig",
        suffix=".iss",
        prefix=".pywing-installer-",
        dir=output_path.parent,
        delete=False,
        newline="\n",
    )
    script_path = Path(handle.name)
    try:
        with handle:
            handle.write(script)
        say(log, f"[fast] creating installer: {output_path.name}")
        try:
            completed = subprocess.run(
                [str(iscc), "/Qp", str(script_path)],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            raise RuntimeError(
                f"failed to create installer {output_path.name}: "
                f"could not run {iscc}: {exc}"
            ) from exc
        if completed.returncode != 0:
            output_path.unlink(missing_ok=True)
            detail = (completed.stderr or completed.stdout or "").strip()
            message = (
                f"failed to create installer {output_path.name} "
                f"(ISCC exit code {completed.returncode})"
            )
            if detail:
                message += f"\n{detail}"
            raise RuntimeError(message)
        if not output_path.is_file():
            raise RuntimeError(
                f"Inno Setup did not produce expected installer: {output_path}"
            )
    finally:
        script_path.unlink(missing_ok=True)
    return output_path
