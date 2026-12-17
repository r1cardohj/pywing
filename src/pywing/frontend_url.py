"""Resolve the application URL for App without importing dev-server helpers."""

from __future__ import annotations

import os
from pathlib import Path


def frontend_url(
    *,
    default: str | None = None,
    base_dir: str | Path | None = None,
) -> str:
    """Resolve URL for App: Vite in ``pywing dev``, else toml ``app.url``, else pywing://."""
    env = os.environ.get("PYWING_DEV_URL")
    if env:
        return env
    if default is not None:
        return default

    from pywing.project import try_load_project

    start = Path(base_dir) if base_dir is not None else None
    project = try_load_project(start)
    if project is not None:
        return project.url

    from pywing.protocol import PYWING_INDEX_URL

    return PYWING_INDEX_URL
