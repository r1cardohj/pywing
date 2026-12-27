"""Runs the bridge.js behavior tests with Node (no browser needed)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_bridge_js_events() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the bridge.js tests")

    for name in ("bridge_events.test.cjs", "bridge_streams.test.cjs"):
        script = Path(__file__).parent / "js" / name
        result = subprocess.run(
            [node, str(script)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr
