"""pywing backend entry (src-pywing)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from pywing import App, command
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}! (from Python)"


@command
async def slow_greet(name: str = "world") -> str:
    await asyncio.sleep(0.3)
    return f"Hello, {name}! (async)"


if __name__ == "__main__":
    app = App(
        base_dir=ROOT,
        debug=os.environ.get("PYWING_DEV") == "1",
    )
    app.run()
