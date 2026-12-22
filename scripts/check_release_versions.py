"""Check lockstep Python/npm versions before CI builds or registry publishing."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION_PATTERN = re.compile(
    r"^(\d+\.\d+\.\d+)(?:(a|b|rc)(\d+)|-(alpha|beta|rc)\.(\d+))$",
    re.IGNORECASE,
)


def normalize_version(value: str) -> str:
    """Normalize the PEP 440 and npm prerelease spellings used by pywing."""
    text = value.strip().lower()
    if re.fullmatch(r"\d+\.\d+\.\d+", text):
        return text
    match = _VERSION_PATTERN.fullmatch(text)
    if match is None:
        raise ValueError(f"unsupported package version: {value!r}")
    prefix = match.group(2) or match.group(4)
    normalized_prefix = {"alpha": "a", "beta": "b"}.get(prefix, prefix)
    return f"{match.group(1)}-{normalized_prefix}.{match.group(3) or match.group(5)}"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _extract(pattern: str, path: Path) -> str:
    match = re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise ValueError(f"could not find a package version in {path}")
    return match.group(1)


def check_versions(root: Path = ROOT) -> tuple[str, str]:
    """Return the Python/npm versions, raising on any release inconsistency."""
    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    python_version = pyproject["project"]["version"]
    python_files = {
        "src/pywing/__init__.py": _extract(
            r'^__version__ = "([^"]+)"$', root / "src/pywing/__init__.py"
        ),
        "uv.lock": next(
            (
                package["version"]
                for package in tomllib.loads(
                    (root / "uv.lock").read_text(encoding="utf-8")
                )["package"]
                if package["name"] == "pywing" and "editable" in package.get("source", {})
            ),
            None,
        ),
    }
    for name, version in python_files.items():
        if version != python_version:
            raise ValueError(
                f"Python version mismatch: pyproject.toml={python_version}, {name}={version}"
            )

    package = _read_json(root / "packages/api/package.json")
    npm_version = package["version"]
    package_lock = _read_json(root / "packages/api/package-lock.json")
    template = _read_json(root / "src/pywing/templates/app/package.json")
    npm_files = {
        "packages/api/package-lock.json": package_lock["version"],
        'packages/api/package-lock.json packages[""]': package_lock["packages"][""][
            "version"
        ],
        "packages/api/src/version.ts": _extract(
            r'export const PYWING_API_VERSION = "([^"]+)";',
            root / "packages/api/src/version.ts",
        ),
        "app template @pywing/api dependency": template["dependencies"]["@pywing/api"],
    }
    for name, version in npm_files.items():
        if version != npm_version:
            raise ValueError(
                f"npm version mismatch: package.json={npm_version}, {name}={version}"
            )

    normalized_python = normalize_version(python_version)
    normalized_npm = normalize_version(npm_version)
    if normalized_python != normalized_npm:
        raise ValueError(
            "Python/npm release mismatch after normalization: "
            f"{python_version} ({normalized_python}) != {npm_version} ({normalized_npm})"
        )
    return python_version, npm_version


def main() -> int:
    try:
        python_version, npm_version = check_versions()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        print(f"release version check failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"release versions match: pywing={python_version}, "
        f"@pywing/api={npm_version} (normalized {normalize_version(python_version)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
