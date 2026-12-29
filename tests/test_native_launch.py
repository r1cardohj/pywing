from __future__ import annotations

from pathlib import Path

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE

from pywing.automation_client import AutomationClientError
from pywing.testing import launch

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="native launch E2E requires native UI on Windows or macOS",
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

SHOWCASE_PROJECT = Path("examples/native-showcase")


def test_launch_drives_native_showcase_features(tmp_path: Path) -> None:
    with launch(SHOWCASE_PROJECT, startup_timeout=25.0) as app:
        light_shot = app.screenshot(tmp_path / "light.png")
        assert "scroll_y = 0 " in app.text("scroll_y =")

        app.click("滚到底部")
        bottom_text = app.text("scroll_y =")
        assert "99999" not in bottom_text and "0 DIP" not in bottom_text

        app.click("回到顶部")
        assert "scroll_y = 0 " in app.text("scroll_y =")

        app.click("外部插入前缀")
        assert "[外部#1]" in app.text("[外部#1]")

        app.click("展开浮层菜单")
        app.click("Beta")
        assert "已选择：Beta" in app.text("已选择：Beta")

        app.click("切到深色主题")
        dark_shot = app.screenshot(tmp_path / "dark.png")
        assert light_shot.read_bytes() != dark_shot.read_bytes()

        app.click("打开 Modal")
        app.click("知道了，关闭")
        snapshot = app.snapshot()
        assert "Overlay Modal" not in snapshot
