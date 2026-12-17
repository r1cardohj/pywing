"""Generate ``build-manifest.json`` for a fast bundle."""

from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pywing.project import PywingProject

from .deps import DependencyPlan
from .runtime import runtime_python_version, runtime_triple

MANIFEST_SCHEMA_VERSION = 1
MANIFEST_FILENAME = "build-manifest.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def app_version(project: PywingProject) -> str | None:
    pyproject_path = project.root / "pyproject.toml"
    if not pyproject_path.is_file():
        return None
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    project_table = data.get("project")
    if not isinstance(project_table, dict):
        return None
    version = project_table.get("version")
    return str(version) if version else None


def _file_entries(
    bundle_dir: Path,
    *,
    manifest_path: Path,
    runtime_relpath: str,
) -> list[dict[str, Any]]:
    manifest_rel = manifest_path.relative_to(bundle_dir).as_posix()
    runtime_prefix = runtime_relpath.strip("/")
    entries: list[dict[str, Any]] = []
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(bundle_dir).as_posix()
        if relative == manifest_rel:
            continue
        if relative == runtime_prefix or relative.startswith(runtime_prefix + "/"):
            continue
        entries.append(
            {
                "path": relative,
                "size": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
        )
    return entries


def write_manifest(
    bundle_dir: Path,
    project: PywingProject,
    plan: DependencyPlan,
    *,
    entry_rel: str,
    runtime_hooks: list[str],
    runtime_dir: Path | None = None,
    manifest_dir: Path | None = None,
    runtime_relpath: str = "runtime",
    layout: str = "directory",
    resources_relpath: str | None = None,
    extra_resources: list[dict[str, str]] | None = None,
    signing: dict[str, Any] | None = None,
    notarization: dict[str, Any] | None = None,
    artifacts: list[dict[str, str]] | None = None,
) -> Path:
    manifest_dir = manifest_dir or bundle_dir
    manifest_path = manifest_dir / MANIFEST_FILENAME
    runtime_info = {
        "path": runtime_relpath,
        "triple": runtime_triple(),
        "python": (
            runtime_python_version(runtime_dir)
            if runtime_dir is not None
            else f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        ),
    }
    packages = [
        {
            "name": package.name,
            "version": package.version,
            "reasons": sorted(package.reasons),
            "extras": sorted(package.extras),
            "hooks": sorted(package.hooks),
        }
        for package in plan.packages
    ]
    manifest = {
        "schema": MANIFEST_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "app": {
            "name": project.name,
            "version": app_version(project),
            "entry": entry_rel,
        },
        "layout": layout,
        "runtime": runtime_info,
        "packages": packages,
        "hooks": plan.hooks_applied,
        "runtime_hooks": runtime_hooks,
        "resources": {
            "path": resources_relpath,
            "extra": extra_resources or [],
        },
        "signing": signing or {"enabled": False},
        "notarization": notarization
        or {"enabled": False, "credentials": None, "target": None},
        "artifacts": artifacts or [],
        "excluded": plan.excluded,
        "warnings": plan.warnings,
        "files": _file_entries(
            bundle_dir,
            manifest_path=manifest_path,
            runtime_relpath=runtime_relpath,
        ),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest_path
