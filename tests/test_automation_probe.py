"""Runs the automation probe.js behavior tests with Node (no browser needed)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


def test_automation_probe_js() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the automation probe tests")

    script = Path(__file__).parent / "js" / "automation_probe.test.cjs"
    result = subprocess.run(
        [node, str(script)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
