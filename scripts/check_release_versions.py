"""Check Python package versions agree before CI builds or publishing."""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _extract(pattern: str, path: Path) -> str:
    match = re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise ValueError(f"could not find a package version in {path}")
    return match.group(1)


def check_versions(root: Path = ROOT) -> str:
    """Return the Python package version, raising on any release inconsistency."""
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
    return python_version


def main() -> int:
    try:
        version = check_versions()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        print(f"release version check failed: {exc}", file=sys.stderr)
        return 1
    print(f"release version consistent: pywing={version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
