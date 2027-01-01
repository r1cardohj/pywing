"""Live native E2E tests for TextArea multiline editing and text commands."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from pywing.testing import launch

ROOT = Path(__file__).resolve().parents[1]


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


def _write_project(tmp_path: Path, name: str, source: str) -> Path:
    project = tmp_path / name
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        f'[app]\nname = "{name}"\nentry = "src-pywing/main.py"\n'
        f'title = "{name}"\nui = "native"\n',
        encoding="utf-8",
    )
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


def test_textarea_multiline_editing_undo_and_text_commands(tmp_path: Path) -> None:
    source = '''
from pywing import App, Button, Column, NativeView, Row, Signal, Text
from pywing.ui import CodeEditor, TextArea

body = Signal("alpha\\nbeta")
code_body = Signal("line1\\nline2")
stats = Signal("")
replaced = Signal("replaced=0")
found_label = Signal("found=-1")
submits = Signal("submits=0")
holder = {}

def update_stats(v):
    holder["last_value"] = v
    stats.set(f"lines={len(v.splitlines())} chars={len(v)}")

def do_undo_api():
    ok = holder["area"].undo()
    holder["last_undo"] = ok

def do_insert_api():
    area = holder["area"]
    area.set_selection(0, 0)
    area.insert_text("> ")

def do_replace_all_api():
    area = holder["area"]
    replaced.set(f"replaced={area.replace_all('beta', 'BETA')}")

def do_find_api():
    area = holder["area"]
    idx = area.find("BETA")
    found_label.set(f"found={idx}")

def do_insert_over_find():
    holder["area"].insert_text("SEEN")

def on_submit():
    submits.set(f"submits={int(submits.value.split('=')[1]) + 1}")

def ui():
    area = TextArea(
        body,
        placeholder="Multiline body",
        on_change=update_stats,
        on_submit=on_submit,
        width=560,
        height=150,
        word_wrap=True,
        tab_indent=True,
        tab_width=4,
    )
    holder["area"] = area
    return Column(
        area,
        Text(stats.map(lambda s: s or "lines=0")),
        Text(replaced),
        Text(found_label),
        Text(submits),
        Row(
            Button("Undo API", on_click=do_undo_api, width=120, height=36),
            Button("Insert API", on_click=do_insert_api, width=120, height=36),
            Button("Replace All API", on_click=do_replace_all_api, width=130, height=36),
            gap=8,
        ),
        Row(
            Button("Find API", on_click=do_find_api, width=120, height=36),
            Button("Insert Over Find", on_click=do_insert_over_find, width=140, height=36),
            gap=8,
        ),
        CodeEditor(code_body, placeholder="Code body", width=560, height=80),
        padding=16,
        gap=8,
        width=680,
        height=620,
    )

update_stats("alpha\\nbeta")
App(
    title="TextArea E2E",
    width=700,
    height=660,
    splash=False,
    content=NativeView(ui),
).run()
'''
    project = _write_project(tmp_path, "textarea-e2e", source)

    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="textarea-e2e",
        screenshots_dir=tmp_path / "shots",
    ) as sess:
        sel = "Multiline body"
        sess.wait_for("lines=", text="lines=2 chars=10", timeout=20.0)
        assert sess.text(sel) == "alpha\nbeta"

        # fill with multiline text via Ctrl+A + text input -> \n preserved.
        sess.fill(sel, "alpha\nbeta\ngamma")
        sess.wait_for("lines=", text="lines=3", timeout=10.0)
        assert sess.text(sel) == "alpha\nbeta\ngamma"

        # Plain Enter inserts a newline at logical End, then type_text appends a line.
        sess.key("End")
        sess.key("Enter")
        sess.type_text("delta")
        sess.wait_for("lines=", text="lines=4", timeout=10.0)
        assert sess.text(sel) == "alpha\nbeta\ngamma\ndelta"

        # Native engine undo/redo via keyboard shortcuts updates UI and value_signal.
        sess.key("Ctrl+Z")
        _wait_value(sess, sel, "alpha\nbeta\ngamma\n")
        assert "lines=3" in sess.text("lines=")
        sess.key("Ctrl+Shift+Z")
        _wait_value(sess, sel, "alpha\nbeta\ngamma\ndelta")
        assert "lines=4" in sess.text("lines=")

        # Ctrl+Enter fires on_submit without inserting a newline.
        sess.key("Ctrl+Enter")
        sess.wait_for("submits=", text="submits=1", timeout=10.0)
        assert sess.text(sel) == "alpha\nbeta\ngamma\ndelta"

        # Programmatic text_command buttons round-trip host sync -> engine -> Signal.
        sess.click("Insert API")
        sess.wait_for("lines=", text="lines=4", timeout=10.0)
        assert sess.text(sel).startswith("> alpha")
        assert sess.text(sel) == "> alpha\nbeta\ngamma\ndelta"

        sess.click("Undo API")
        _wait_value(sess, sel, "alpha\nbeta\ngamma\ndelta")

        sess.click("Replace All API")
        sess.wait_for("replaced=", text="replaced=1", timeout=10.0)
        _wait_value(sess, sel, "alpha\nBETA\ngamma\ndelta")

        sess.click("Find API")
        sess.wait_for("found=", text="found=6", timeout=10.0)
        sess.click("Insert Over Find")
        _wait_value(sess, sel, "alpha\nSEEN\ngamma\ndelta")

        # Tab inserts 4 spaces and keeps focus in the editor; Shift+Tab outdents.
        sess.click(sel)
        sess.key("Ctrl+Home")
        sess.key("Tab")
        _wait_value(sess, sel, "    alpha\nSEEN\ngamma\ndelta")
        sess.key("Shift+Tab")
        _wait_value(sess, sel, "alpha\nSEEN\ngamma\ndelta")
        sess.type_text("Q")
        _wait_value(sess, sel, "Qalpha\nSEEN\ngamma\ndelta")

        # CodeEditor preset: no soft wrap, Tab inserts 4 spaces, wheel works without crashing.
        csel = "Code body"
        sess.click(csel)
        sess.key("Ctrl+Home")
        sess.key("Tab")
        _wait_value(sess, csel, "    line1\nline2")
        sess.key("Ctrl+End")
        sess.key("Enter")
        sess.type_text("line3")
        _wait_value(sess, csel, "    line1\nline2\nline3")
        sess.wheel(csel, dy=120.0)
        assert sess.text(csel) == "    line1\nline2\nline3"


def _wait_value(sess, selector: str, expected: str) -> None:
    deadline = time.monotonic() + 10.0
    last = None
    while time.monotonic() < deadline:
        last = sess.text(selector)
        if last == expected:
            return
        time.sleep(0.1)
    raise AssertionError(f"expected {expected!r}, last value {last!r}")
