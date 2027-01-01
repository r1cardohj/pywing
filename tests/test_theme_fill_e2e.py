"""Native E2E: automation fill("") clears TextInput and TextArea + Python Signals."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pytest

from pywing.testing import launch

pytestmark = pytest.mark.skipif(
    sys.platform not in ("win32", "darwin"),
    reason="native pywing_host binary is available only on Windows and macOS",
)


def _host_exe() -> Path | None:
    if sys.platform not in ("win32", "darwin"):
        return None
    from pywing.host.launcher import host_exe_path

    exe = host_exe_path()
    return exe if exe.is_file() else None


_HOST_EXE = _host_exe()

pytestmark = pytest.mark.skipif(
    _HOST_EXE is None,
    reason="native pywing_host binary is not built or packaged",
)


def _write_project(tmp_path: Path) -> Path:
    project = tmp_path / "fill-empty-e2e"
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        '[app]\nname = "fill-empty-e2e"\nentry = "src-pywing/main.py"\n'
        'title = "Fill Empty E2E"\nui = "native"\n',
        encoding="utf-8",
    )
    source = r'''
from pywing import App, Button, Column, NativeView, Signal, Text, TextInput
from pywing.ui import Table, TableColumn, TextArea, Theme, TreeView

input_sig = Signal("seed")
area_sig = Signal("seed\nlines")
theme_dark = Signal(False)

def toggle_theme():
    set_dark(not theme_dark.value)

from pywing.ui.theme import set_current_theme

def set_dark(dark):
    theme_dark.set(dark)
    set_current_theme(Theme.dark() if dark else Theme.light())

table = Table(
    [{"id": 1, "name": "alpha"}, {"id": 2, "name": "beta"}],
    [TableColumn("name", label="Name")],
    height=160,
)
tree = TreeView([{"label": "root", "key": "r", "children": [{"label": "leaf", "key": "l"}]}], height=140)

def build():
    return Column(
        [
            TextInput(input_sig, placeholder="name-input", width=260, height=32),
            Text(input_sig.map(lambda v: f"input_sig=[{v}]")),
            TextArea(area_sig, placeholder="notes-input", width=260, height=90),
            Text(area_sig.map(lambda v: f"area_sig=[{v}]")),
            Button("Toggle Theme", on_click=toggle_theme),
            table,
            tree,
        ],
        width="fill",
        height="fill",
        padding=12,
        gap=8,
    )

app = App(title="Fill Empty E2E", width=720, height=900, splash=False, content=NativeView(build))
app.run()
'''
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


def _snapshot_text(app: Any) -> str:
    result = app._call("snapshot", {"full": True, "interactive": False})
    return "\n".join(str(e.get("line") or "") for e in result["entries"])


def _wait_for_text(app: Any, needle: str, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        last = _snapshot_text(app)
        if needle in last:
            return
        time.sleep(0.1)
    raise AssertionError(f"text {needle!r} not found in snapshot; last:\n{last}")


def test_automation_fill_empty_clears_input_textarea_and_signals(tmp_path: Path) -> None:
    project = _write_project(tmp_path)
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="fill-empty-e2e",
    ) as app:
        app.fill("name-input", "abc")
        _wait_for_text(app, "input_sig=[abc]")
        app.fill("name-input", "")
        _wait_for_text(app, "input_sig=[]")

        app.fill("notes-input", "hello world")
        _wait_for_text(app, "area_sig=[hello world]")
        app.fill("notes-input", "")
        _wait_for_text(app, "area_sig=[]")

        app.press("Toggle Theme", settle=True)
        app.click("Toggle Theme", settle=True)
