"""Real-window E2E for window-level Action / Shortcut routing on macOS and Windows."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pywing.testing import launch


def _find_host_exe() -> Path | None:
    if sys.platform not in ("win32", "darwin"):
        return None
    from pywing.host.launcher import host_exe_path

    exe = host_exe_path()
    return exe if exe.is_file() else None


_HOST_EXE = _find_host_exe()

pytestmark = pytest.mark.skipif(
    _HOST_EXE is None,
    reason="native pywing_host binary is available only on Windows and macOS",
)


def _write_project(tmp_path: Path) -> Path:
    project = tmp_path / "action-shortcuts"
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        '[app]\nname = "action-shortcuts"\nentry = "src-pywing/main.py"\n'
        'title = "Action Shortcuts"\nui = "native"\n',
        encoding="utf-8",
    )
    source = '''
from pywing import App, Button, Column, Menu, MenuItem, NativeView, Signal, Text
from pywing.ui import Action, Shortcut

menu_count = Signal(0)
shortcut_count = Signal(0)
f9_count = Signal(0)
disabled_count = Signal(0)
button_count = Signal(0)

run_action = Action(
    "Run Demo",
    shortcut="Ctrl+K",
    on_trigger=lambda: menu_count.update(lambda n: n + 1),
)
disabled_action = Action(
    "Disabled Demo",
    shortcut="Ctrl+Shift+D",
    on_trigger=lambda: disabled_count.update(lambda n: n + 1),
    enabled=False,
)
palette_shortcut = Shortcut(
    "Ctrl+Shift+P",
    on_trigger=lambda: shortcut_count.update(lambda n: n + 1),
)
button_action = Action(
    "Run Button Action",
    on_trigger=lambda: button_count.update(lambda n: n + 1),
)

menu = Menu(
    items=(
        MenuItem(
            "app",
            "App",
            submenu=Menu(
                items=(
                    run_action,
                    disabled_action,
                    MenuItem("f9-item", "Run F9", action=lambda: f9_count.update(lambda n: n + 1), accelerator="F9"),
                )
            ),
        ),
    )
)

def build():
    return Column(
        Text(menu_count.map(lambda n: f"menu-count={n}")),
        Text(shortcut_count.map(lambda n: f"shortcut-count={n}")),
        Text(f9_count.map(lambda n: f"f9-count={n}")),
        Text(disabled_count.map(lambda n: f"disabled-count={n}")),
        Text(button_count.map(lambda n: f"button-count={n}")),
        Button(action=button_action, width=240, height=36),
        padding=20, gap=12, width="fill", height="fill",
    )

app = App(
    title="Action Shortcuts E2E",
    width=560, height=380,
    menu=menu,
    actions=[palette_shortcut],
    splash=False,
    content=NativeView(build),
)
app.run()
'''
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


def test_action_and_shortcut_routing_end_to_end(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="action-shortcuts",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        app.wait_for("menu-count=", text="menu-count=0", timeout=15.0)

        # No widget focused: exercises the engine's no-focus root-child key path.
        app.key("Ctrl+K")
        app.wait_for("menu-count=", text="menu-count=1", timeout=15.0)

        # App(actions=[Shortcut(...)]) global chord.
        app.key("Ctrl+Shift+P")
        app.wait_for("shortcut-count=", text="shortcut-count=1", timeout=15.0)

        # Plain MenuItem accelerator routed through the window shortcut router.
        app.key("F9")
        app.wait_for("f9-count=", text="f9-count=1", timeout=15.0)

        # Disabled Action shortcut must be inert.
        app.key("Ctrl+Shift+D")
        assert "disabled-count=0" in app.text("disabled-count=0")

        # Click the Action-backed button (moves focus onto a widget) and press
        # Ctrl+K again: shortcut still fires once per key press.
        app.click("Run Button Action")
        app.wait_for("button-count=", text="button-count=1", timeout=15.0)
        app.key("Ctrl+K")
        app.wait_for("menu-count=", text="menu-count=2", timeout=15.0)
        assert "disabled-count=0" in app.text("disabled-count=0")
