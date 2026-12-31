#!/usr/bin/env python3
"""Write pywing_build_stamp.h for native C++ builds."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path


def _load_freshness_module(repo: Path):
    module_path = repo / "src" / "pywing" / "host" / "native_freshness.py"
    spec = importlib.util.spec_from_file_location("pywing_native_freshness", module_path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load native_freshness.py at {module_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    repo = args.repo.resolve()

    module = _load_freshness_module(repo)
    build_dir = repo / "native" / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    header = build_dir / module.STAMP_HEADER_NAME
    header.write_text(module.build_stamp_header(repo), encoding="utf-8")
    print(f"native build stamp {module.build_stamp(repo)[:26]}... -> {header}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
