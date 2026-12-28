from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pywing.automation_client import AutomationClientError
from pywing.platforms.win.native import DLL_PATH
from pywing.testing import launch

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not DLL_PATH.is_file(),
    reason="native launch E2E requires Windows and pywing_native.dll",
)

PROJECT = Path("examples/native-greeting")


def test_launch_drives_native_greeting(tmp_path: Path) -> None:
    with launch(PROJECT, startup_timeout=20.0) as app:
        assert app.windows()
        app.fill("text=Enter your name", "Ada")
        diff = app.click("Greet")
        assert "Hello, Ada!" in diff
        assert (
            app.wait_for("Hello, Ada!", text="Hello, Ada!", timeout=5.0)
            == "Hello, Ada!"
        )

        textbox = "text=Enter your name"
        app.key("Ctrl+A", selector=textbox)
        app.type_text("Grace")
        assert app.text(textbox) == "Grace"

        shot = app.screenshot(tmp_path / "native-launch.png")
        assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert shot.stat().st_size > 1000

        with pytest.raises(AutomationClientError, match="only supported for WebView"):
            app.eval("1 + 1")


def test_launch_native_failure_attaches_ui_snapshot_and_screenshot(
    tmp_path: Path,
) -> None:
    shots = tmp_path / "failure-shots"
    with pytest.raises(AssertionError, match="native boom") as excinfo:
        with launch(
            PROJECT,
            startup_timeout=20.0,
            screenshots_dir=shots,
        ) as app:
            app.fill("text=Enter your name", "BeforeFailure")
            raise AssertionError("native boom")

    notes = "\n".join(getattr(excinfo.value, "__notes__", []))
    assert "Last UI snapshot (window=" in notes
    assert "BeforeFailure" in notes
    saved = list(shots.glob("e2e-failure-*.png"))
    assert len(saved) == 1
    assert saved[0].stat().st_size > 1000
