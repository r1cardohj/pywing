from __future__ import annotations

from pathlib import Path

from pywing.devprotocol import classify_change
from pywing.devserver import _ChangeTracker, _should_ignore


def test_should_ignore_pycache(tmp_path: Path) -> None:
    root = tmp_path
    (root / "__pycache__").mkdir()
    path = root / "__pycache__" / "x.pyc"
    path.write_text("x", encoding="utf-8")
    assert _should_ignore(path, root) is True


def test_classify_vite_layout(tmp_path: Path) -> None:
    root = tmp_path
    (root / "src").mkdir()
    (root / "src-pywing").mkdir()
    html = root / "index.html"
    html.write_text("<html></html>", encoding="utf-8")
    js = root / "src" / "main.js"
    js.write_text("console.log(1)\n", encoding="utf-8")
    py = root / "src-pywing" / "main.py"
    py.write_text("print(1)\n", encoding="utf-8")
    toml = root / "pywing.toml"
    toml.write_text("[app]\nname='x'\n", encoding="utf-8")

    assert classify_change(html, root) == "ui"
    assert classify_change(js, root) == "ui"
    assert classify_change(py, root) == "python"
    assert classify_change(toml, root) == "python"


def test_change_tracker_ignores_unchanged_modified_events(tmp_path: Path) -> None:
    root = tmp_path
    (root / "src-pywing").mkdir()
    py = root / "src-pywing" / "main.py"
    py.write_text("print(1)\n", encoding="utf-8")

    tracker = _ChangeTracker(root)

    # Metadata/access-time-only updates and open/close events are not edits.
    assert tracker.accept("opened", py) is False
    assert tracker.accept("closed_no_write", py) is False
    assert tracker.accept("attrib", py) is False
    assert tracker.accept("modified", py) is False

    # Change length so (mtime_ns, size) cannot collide on coarse FS clocks
    # (Windows CI often keeps the same mtime for same-size rewrites).
    py.write_text("print(22)\n", encoding="utf-8")
    assert tracker.accept("modified", py) is True
    assert tracker.accept("modified", py) is False


def test_change_tracker_tracks_created_and_deleted_files(tmp_path: Path) -> None:
    root = tmp_path
    (root / "src-pywing").mkdir()
    tracker = _ChangeTracker(root)
    created = root / "src-pywing" / "extra.py"
    created.write_text("x = 1\n", encoding="utf-8")

    assert tracker.accept("created", created) is True
    assert tracker.accept("modified", created) is False

    created.unlink()
    assert tracker.accept("deleted", created) is True
