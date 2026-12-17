"""Fast bundle: cached standalone CPython runtime, native launcher, and
automatic dependency collection for pywing apps.
"""

from __future__ import annotations

from .runtime import (
    cache_root,
    ensure_runtime,
    resolve_runtime_asset,
    runtime_python,
    runtime_python_series,
    runtime_triple,
)
from .launcher import (
    build_launcher,
    launcher_arch,
    launcher_filename,
    packaged_launcher_path,
)

__all__ = [
    "build_fast",
    "build_launcher",
    "cache_root",
    "ensure_runtime",
    "launcher_arch",
    "launcher_filename",
    "packaged_launcher_path",
    "resolve_runtime_asset",
    "runtime_python",
    "runtime_python_series",
    "runtime_triple",
]


def build_fast(*args, **kwargs):
    # Kept as a thin wrapper so importing pywing.fastbuild stays cheap and
    # avoids importing dependency-resolution code until a build is requested.
    from .builder import build_fast as _build_fast

    return _build_fast(*args, **kwargs)
