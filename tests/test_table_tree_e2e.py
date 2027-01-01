"""Real native window E2E tests for Table and TreeView."""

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
    project = tmp_path / "table-tree-e2e"
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        '[app]\nname = "table-tree-e2e"\nentry = "src-pywing/main.py"\n'
        'title = "Table Tree E2E"\nui = "native"\n',
        encoding="utf-8",
    )
    source = r'''
from pywing import App, Button, Column, NativeView, Row, Signal, Text
from pywing.ui import Stack, Table, TableColumn, TextInput, TreeView

rows = [{"id": i, "name": f"Item {i}", "size": i * 2} for i in range(200)]
page_index = Signal(0)
selected_sig = Signal("Selected key: none")
search_sig = Signal("")


def on_model_change():
    row7 = table.model.row_by_key(7)
    row7_sig.set(f"Row 7 value: {row7['name']}" if row7 else "Row 7 value: missing")


def on_select(keys):
    selected_sig.set(f"Selected key: {keys[0]}" if keys else "Selected key: none")


table = Table(
    rows,
    [
        TableColumn("name", label="Name", width=2.0, editable=True, min_width=80),
        TableColumn("size", label="Size", width=1.0, min_width=60),
    ],
    row_height=32.0,
    header_height=36.0,
    height=500.0,
    width="fill",
    on_select=on_select,
)
table.model.subscribe(on_model_change)
row7_sig = Signal("Row 7 value: Item 7")

search_input = TextInput(
    search_sig,
    placeholder="Filter table",
    on_change=lambda text: table.set_filter(text),
    height=32.0,
    width=240.0,
)

tree_sel_sig = Signal("Tree selected: none")
tree = TreeView(
    [
        {
            "label": "dir1",
            "key": "dir1",
            "children": [
                {"label": "file1", "key": "file1"},
                {"label": "file2", "key": "file2"},
            ],
        },
        {
            "label": "dir2",
            "key": "dir2",
            "children": [{"label": "other", "key": "other"}],
        },
    ],
    expand_all=True,
    row_height=32.0,
    height=420.0,
    width="fill",
    on_select=lambda node: tree_sel_sig.set(f"Tree selected: {node.label}"),
)
tree_count_text = Text(tree._flat_signal.map(lambda items: f"Tree visible: {len(items)}"))

table_page = Column(
    [
        Row(
            [
                search_input,
                Button("Edit row 7", on_click=lambda: table.start_edit(7, "name")),
                Button(
                    "Clear filter",
                    on_click=lambda: (search_sig.set(""), table.set_filter("")),
                ),
                Button("Clear sort", on_click=lambda: table.set_sort(None)),
            ],
            gap=8,
            width="fill",
        ),
        Text(selected_sig, font_size=13),
        Text(row7_sig, font_size=13),
        table,
    ],
    gap=6,
    width="fill",
    height=620.0,
)

tree_page = Column(
    [
        Text(tree_sel_sig, font_size=14),
        tree_count_text,
        tree,
    ],
    gap=8,
    width="fill",
    height=620.0,
)


def build():
    return Column(
        Row(
            [
                Button("Show Table Page", on_click=lambda: page_index.set(0)),
                Button("Show Tree Page", on_click=lambda: page_index.set(1)),
            ],
            gap=8,
        ),
        Stack(table_page, tree_page, index=page_index, mode="single", width="fill", height=640.0),
        width="fill",
        height="fill",
        padding=12,
        gap=10,
    )


app = App(
    title="Table Tree E2E",
    width=940,
    height=860,
    splash=False,
    content=NativeView(build),
)
app.run()
'''
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


@pytest.fixture(scope="module")
def session(tmp_path_factory: pytest.TempPathFactory) -> Any:
    project = _write_project(tmp_path_factory.mktemp("table-tree-e2e"))
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="table-tree-e2e",
    ) as app:
        yield app


def _entries(app: Any) -> list[dict[str, Any]]:
    result = app._call("snapshot", {"full": True, "interactive": False})
    return list(result["entries"])


def _wait_until(predicate: Any, timeout: float = 8.0) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(0.1)
    raise AssertionError(f"condition not met within {timeout}s (last={last!r})")


def _role_entries(entries: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    return [e for e in entries if e["role"] == role]


def _first_row_cells(app: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entries = _entries(app)
    headers = sorted(
        _role_entries(entries, "columnheader"), key=lambda e: e["bounds"]["x"]
    )
    rows = sorted(_role_entries(entries, "row"), key=lambda e: e["bounds"]["y"])
    assert rows, "expected at least one materialized body row"
    row_node = rows[0]["node"]
    cells = sorted(
        [
            e
            for e in _role_entries(entries, "gridcell")
            if e.get("parent") == row_node
        ],
        key=lambda e: e["bounds"]["x"],
    )
    return headers, cells


def test_table_native_virtualization_sort_filter_select_edit_resize(session: Any) -> None:
    app = session
    app.wait_for("Item 0", timeout=15.0)
    entries = _entries(app)
    role_rows = _role_entries(entries, "row")
    assert 0 < len(role_rows) < 60, f"materialized row count = {len(role_rows)}"
    assert "Item 199" not in app.snapshot()

    headers, cells = _first_row_cells(app)
    assert len(headers) == 2 and len(cells) == 2
    for h, c in zip(headers, cells, strict=True):
        assert float(h["bounds"]["width"]) == pytest.approx(
            float(c["bounds"]["width"]), abs=1.5
        )
        assert float(h["bounds"]["x"]) == pytest.approx(
            float(c["bounds"]["x"]), abs=1.5
        )

    # Three-state header sort cycle: asc -> desc -> unsorted.
    app.click("Name")
    _wait_until(
        lambda: (cells_now := _first_row_texts_by_x(app))
        and cells_now[0] == "Item 0"
        and any("↑" in t for t in _all_texts(app))
    )
    app.click("Name")
    desc_first = _wait_until(
        lambda: (vals := _first_row_texts_by_x(app)) and vals[0] == "Item 99" and vals
    )
    assert desc_first[0] == "Item 99"
    app.click("Name")
    _wait_until(lambda: _first_row_texts_by_x(app)[0] == "Item 0")

    # Filter via search textbox placeholder selector.
    app.fill("Filter table", "Item 7")
    _wait_until(lambda: "Item 7" in _all_texts(app))
    snap = app.snapshot()
    assert "Item 7" in snap and "Item 99" not in snap
    assert len(_role_entries(_entries(app), "row")) < 60

    # Select filtered row by clicking its label Text node (filter textbox also has value Item 7).
    label_entry = next(
        e for e in _entries(app) if e["role"] == "text" and e["text"] == "Item 7"
    )
    app.click(label_entry["ref"])
    app.wait_for("Selected key: 7", text="Selected key: 7", timeout=10.0)

    # Edit row 7 cell through the native TextInput editor and commit with Enter.
    app.click("Clear filter")
    app.click("Clear sort")
    app.click("Edit row 7")
    _wait_until(
        lambda: any(
            e.get("placeholder") == "Cell editor" for e in _entries(app)
        )
    )
    app.fill("Cell editor", "Renamed")
    app.key("Enter", selector="Cell editor")
    _wait_until(
        lambda: not any(
            e.get("placeholder") == "Cell editor" for e in _entries(app)
        )
    )
    app.wait_for("Row 7 value: Renamed", text="Row 7 value: Renamed", timeout=10.0)
    assert "Renamed" in app.snapshot()

    # Escape cancels without modifying committed value.
    app.click("Edit row 7")
    _wait_until(
        lambda: any(
            e.get("placeholder") == "Cell editor" for e in _entries(app)
        )
    )
    app.fill("Cell editor", "Discarded")
    app.key("Escape", selector="Cell editor")
    _wait_until(
        lambda: not any(
            e.get("placeholder") == "Cell editor" for e in _entries(app)
        )
    )
    assert "Discarded" not in app.snapshot()
    app.wait_for("Row 7 value: Renamed", text="Row 7 value: Renamed", timeout=5.0)

    # Drag first column separator and verify header/body tracks stay aligned.
    headers_before, _ = _first_row_cells(app)
    w0_before = float(headers_before[0]["bounds"]["width"])
    app.drag("role=separator", dx=80.0, dy=0.0)
    headers_after, cells_after = _first_row_cells(app)
    w0_after = float(headers_after[0]["bounds"]["width"])
    assert w0_after > w0_before + 30.0, f"{w0_before} -> {w0_after}"
    for h, c in zip(headers_after, cells_after, strict=True):
        assert float(h["bounds"]["width"]) == pytest.approx(
            float(c["bounds"]["width"]), abs=1.5
        )
        assert float(h["bounds"]["x"]) == pytest.approx(
            float(c["bounds"]["x"]), abs=1.5
        )


def _all_texts(app: Any) -> list[str]:
    return [e["text"] for e in _entries(app) if e["role"] == "text" and e["text"]]


def _first_row_texts_by_x(app: Any) -> list[str]:
    entries = _entries(app)
    rows = sorted(_role_entries(entries, "row"), key=lambda e: e["bounds"]["y"])
    if not rows:
        return []
    r0 = rows[0]
    x0 = float(r0["bounds"]["x"])
    w0 = float(r0["bounds"]["width"])
    y_mid = float(r0["bounds"]["y"]) + float(r0["bounds"]["height"]) / 2.0
    matches = [
        e
        for e in entries
        if e["role"] == "text"
        and x0 <= float(e["bounds"]["x"]) + float(e["bounds"]["width"]) / 2.0 <= x0 + w0
        and abs(float(e["bounds"]["y"]) + float(e["bounds"]["height"]) / 2.0 - y_mid) < 8.0
    ]
    matches.sort(key=lambda e: e["bounds"]["x"])
    return [e["text"] for e in matches]


def _dir1_toggle_ref(app: Any) -> str:
    entries = _entries(app)
    dir1_labels = [e for e in entries if e["role"] == "text" and e["text"] == "dir1"]
    assert dir1_labels, "dir1 label missing"
    target_y = float(dir1_labels[0]["bounds"]["y"]) + float(dir1_labels[0]["bounds"]["height"]) / 2.0
    toggles = _role_entries(entries, "tree-toggle")
    assert toggles, "no tree-toggle roles found"
    closest = min(
        toggles,
        key=lambda e: abs(
            float(e["bounds"]["y"]) + float(e["bounds"]["height"]) / 2.0 - target_y
        ),
    )
    return str(closest["ref"])


def test_tree_native_expand_collapse_and_select(session: Any) -> None:
    app = session
    app.click("Show Tree Page")
    app.wait_for("dir1", timeout=10.0)
    app.wait_for("file1", timeout=10.0)
    app.wait_for("Tree visible: 5", text="Tree visible: 5", timeout=10.0)

    toggle_ref = _dir1_toggle_ref(app)
    app.click(toggle_ref)
    app.wait_for("Tree visible: 3", text="Tree visible: 3", timeout=10.0)
    _wait_until(lambda: "file1" not in app.snapshot())
    assert "dir2" in app.snapshot()

    toggle_ref = _dir1_toggle_ref(app)
    app.click(toggle_ref)
    app.wait_for("Tree visible: 5", text="Tree visible: 5", timeout=10.0)
    app.wait_for("file1", timeout=10.0)

    app.click("file1")
    app.wait_for("Tree selected: file1", text="Tree selected: file1", timeout=10.0)
