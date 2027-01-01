"""Real native window E2E tests for Grid, Stack, and Splitter layout primitives."""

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
    project = tmp_path / "layout-primitives-e2e"
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        '[app]\nname = "layout-primitives-e2e"\nentry = "src-pywing/main.py"\n'
        'title = "Layout Primitives E2E"\nui = "native"\n',
        encoding="utf-8",
    )
    source = r'''
from pywing import App, Button, Column, NativeView, Signal, Text
import pywing.ui.protocol as p
from pywing.ui import Grid, Splitter, Stack

page_one_box = Column(
    Text("Page One Content"), width="fill", height=60, background="#dbeafe",
    role="page-one-box",
)
page_two_inner = Column(
    Text("Page Two Content"), width="fill", height=120, background="#dcfce7",
    role="page-two-box",
)

stack = Stack(page_one_box, page_two_inner, mode="single", width="fill")
stack._property(p.PROP_ROLE, "page-stack")

grid = Grid(
    Column(Text("C1"), width="fill", height=48, background="#fee2e2", role="grid-c1"),
    Column(Text("C2"), width="fill", height=48, background="#e0e7ff", role="grid-c2"),
    Column(Text("C3"), width="fill", height=48, background="#fef3c7", role="grid-c3"),
    columns=3,
    column_gap=10,
    row_gap=10,
    width="fill",
)
grid._property(p.PROP_ROLE, "demo-grid")

splitter = Splitter(
    Column(Text("Left Pane"), width="fill", height="fill", background="#f1f5f9"),
    Column(Text("Right Pane"), width="fill", height="fill", background="#e2e8f0"),
    orientation="horizontal",
    min_sizes=[40.0, 40.0],
    handle_size=6.0,
    width=696,
    height=180,
)
splitter._property(p.PROP_ROLE, "demo-splitter")
for i, wrapper in enumerate(splitter.pane_wrappers):
    wrapper._property(p.PROP_ROLE, f"split-pane-{i}")

baseline_state = splitter.save_state()
restore_label_sig = Signal("not-restored")
restore_text = Text(restore_label_sig)


def do_restore():
    ok = splitter.restore_state(baseline_state)
    restore_label_sig.set("restored-" + ("true" if ok else "false"))


def build():
    return Column(
        grid,
        splitter,
        restore_text,
        Column(
            Button("Show Page Two", on_click=lambda: stack.set_index(1)),
            Button("Show Page One", on_click=lambda: stack.set_index(0)),
            Button("Restore Split", on_click=do_restore),
            gap=8,
        ),
        stack,
        width="fill",
        height="fill",
        padding=12,
        gap=12,
    )


app = App(
    title="Layout Primitives E2E",
    width=720,
    height=780,
    splash=False,
    content=NativeView(build),
)
app.run()
'''
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


@pytest.fixture(scope="module")
def session(tmp_path_factory: pytest.TempPathFactory) -> Any:
    project = _write_project(tmp_path_factory.mktemp("layout-e2e"))
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="layout-primitives",
    ) as app:
        yield app


def _entries(app: Any) -> list[dict[str, Any]]:
    result = app._call("snapshot", {"full": True, "interactive": False})
    return list(result["entries"])


def _by_role(entries: list[dict[str, Any]], role: str) -> dict[str, Any]:
    for entry in entries:
        if entry["role"] == role:
            return entry
    raise AssertionError(f"role {role!r} not found in snapshot entries")


def _wait_for_condition(predicate: Any, timeout: float = 8.0) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.1)
    raise AssertionError(f"condition not met within {timeout}s (last={last!r})")


def test_stack_switches_pages_without_reserving_hidden_space(session: Any) -> None:
    app = session
    app.wait_for("Page One Content", timeout=10.0)
    entries = _entries(app)
    assert "Page Two Content" not in app.snapshot()
    roles = {e["role"] for e in entries}
    assert "page-one-box" in roles
    assert "page-two-box" not in roles
    stack_initial = _by_role(entries, "page-stack")["bounds"]

    app.click("Show Page Two")
    app.wait_for("Page Two Content", text="Page Two Content", timeout=10.0)
    entries = _entries(app)
    assert "Page One Content" not in app.snapshot()
    roles = {e["role"] for e in entries}
    assert "page-two-box" in roles
    assert "page-one-box" not in roles
    box_two = _by_role(entries, "page-two-box")["bounds"]
    stack_after = _by_role(entries, "page-stack")["bounds"]
    assert box_two["height"] == pytest.approx(120.0, abs=2.0)
    assert stack_after["height"] > float(stack_initial["height"]) + 40.0

    app.click("Show Page One")
    app.wait_for("Page One Content", text="Page One Content", timeout=10.0)
    assert "Page Two Content" not in app.snapshot()


def test_grid_columns_have_equal_width_and_row_alignment(session: Any) -> None:
    app = session
    app.wait_for("C1", timeout=10.0)
    entries = _entries(app)
    b1 = _by_role(entries, "grid-c1")["bounds"]
    b2 = _by_role(entries, "grid-c2")["bounds"]
    b3 = _by_role(entries, "grid-c3")["bounds"]
    for box in (b1, b2, b3):
        assert float(box["width"]) == pytest.approx(225.33, abs=2.5)
        assert float(box["height"]) == pytest.approx(48.0, abs=1.5)
    assert float(b2["x"]) > float(b1["x"]) + float(b1["width"])
    assert float(b3["x"]) > float(b2["x"]) + float(b2["width"])
    assert float(b2["x"]) - float(b1["x"]) == pytest.approx(235.33, abs=3.0)
    assert abs(float(b1["y"]) - float(b2["y"])) < 1.5
    assert abs(float(b2["y"]) - float(b3["y"])) < 1.5


def test_splitter_drag_resizes_panes_and_restores_state(session: Any) -> None:
    app = session
    app.wait_for("Left Pane", timeout=10.0)
    _wait_for_condition(
        lambda: _by_role(_entries(app), "separator")["bounds"]["width"] > 0
    )
    entries = _entries(app)
    p0_before = float(_by_role(entries, "split-pane-0")["bounds"]["width"])
    p1_before = float(_by_role(entries, "split-pane-1")["bounds"]["width"])
    sep = _by_role(entries, "separator")["bounds"]
    assert float(sep["width"]) == pytest.approx(6.0, abs=1.0)
    assert p0_before == pytest.approx(p1_before, abs=2.0)

    app.drag("role=separator", dx=60.0, dy=0.0)
    entries = _entries(app)
    p0_after = float(_by_role(entries, "split-pane-0")["bounds"]["width"])
    p1_after = float(_by_role(entries, "split-pane-1")["bounds"]["width"])
    delta0 = p0_after - p0_before
    delta1 = p1_before - p1_after
    assert delta0 > 30.0, f"pane 0 width delta too small: {p0_before} -> {p0_after}"
    assert abs(delta0 - 60.0) < 15.0, f"unexpected drag delta: {delta0}"
    assert abs(delta0 - delta1) < 3.0, f"pair widths not conserved: {delta0} vs {delta1}"

    app.click("Restore Split")
    app.wait_for("restored-true", timeout=10.0)
    entries = _entries(app)
    p0_restored = float(_by_role(entries, "split-pane-0")["bounds"]["width"])
    assert p0_restored == pytest.approx(p0_before, abs=2.0)
