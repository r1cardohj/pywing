"""Render the frontend bridge with the Python runtime compatibility metadata."""

from __future__ import annotations

from pathlib import Path

from pywing import __version__

BRIDGE_PROTOCOL_VERSION = 1


def bridge_source() -> str:
    """Return bridge.js with package and IPC protocol versions substituted."""

    path = Path(__file__).resolve().parent / "assets" / "bridge.js"
    return (
        path.read_text(encoding="utf-8")
        .replace("__PYWING_VERSION__", __version__)
        .replace("__PYWING_PROTOCOL_VERSION__", str(BRIDGE_PROTOCOL_VERSION))
    )


__all__ = ["BRIDGE_PROTOCOL_VERSION", "bridge_source"]
