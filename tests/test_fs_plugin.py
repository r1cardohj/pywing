"""Tests for the opt-in sandboxed fs plugin (issue #55)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pywing.commands import CommandRegistry
from pywing.plugins.config import (
    load_configured_plugins,
    plugin_import_targets,
)
from pywing.plugins.fs import DEFAULT_MAX_FILE_BYTES, fs
from pywing.testing import InvokeError as MockInvokeError
from pywing.testing import MockRuntime


def _symlink(target: Path, link: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation not permitted here: {exc}")


def test_fs_disabled_by_default_and_no_roots_denies_everything(tmp_path: Path) -> None:
    assert load_configured_plugins({}) == []
    assert load_configured_plugins({"fs": False}) == []
    assert plugin_import_targets({"fs": True}) == ["pywing.plugins.fs"]

    plugin = fs()
    assert plugin.name == "fs"
    assert plugin.roots == []
    assert plugin.commands().keys() == {
        "read_dir",
        "exists",
        "stat",
        "read_text",
        "write_text",
        "mkdir",
        "delete",
    }
    target = str(tmp_path / "a.txt")
    with pytest.raises(PermissionError):
        plugin.read_text(target)
    with pytest.raises(PermissionError):
        plugin.exists(target)
    with pytest.raises(PermissionError):
        plugin.stat(target)
    with pytest.raises(PermissionError):
        plugin.read_dir(str(tmp_path))
    with pytest.raises(PermissionError):
        plugin.write_text(target, "x")
    with pytest.raises(PermissionError):
        plugin.mkdir(str(tmp_path / "d"))
    with pytest.raises(PermissionError):
        plugin.delete(target)


def test_fs_config_options_and_lazy_import(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    loaded = load_configured_plugins(
        {"fs": {"roots": [str(root)], "delete": True, "write": False}}
    )
    assert len(loaded) == 1 and isinstance(loaded[0], fs().__class__)
    plugin = loaded[0]
    assert plugin.roots == [str(root.resolve())]
    plugin.mkdir(str(root / "sub"))
    with pytest.raises(PermissionError, match="write"):
        plugin.write_text(str(root / "sub" / "x.txt"), "x")
    plugin.delete(str(root / "sub"))

    code = (
        "import sys; import pywing.plugins.fs; "
        "print('\\n'.join(sorted(m for m in sys.modules if m.startswith('pywing.plugins.'))))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert "pywing.plugins.fs" in out
    assert "pywing.plugins.dialogs" not in out
    assert "pywing.plugins.clipboard" not in out


def test_fs_root_validation(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        fs(roots=[str(tmp_path / "missing")])
    with pytest.raises(ValueError):
        fs(roots=[str(file_path)])
    with pytest.raises(TypeError):
        fs(roots=str(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        fs(roots=[str(tmp_path)], max_file_bytes=0)


def test_fs_basic_read_write_list_and_stat(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    (root / "sub").mkdir(parents=True)
    plugin = fs(roots=[str(root)])

    written = plugin.write_text(str(root / "b.txt"), "hello")
    assert written["size"] == 5 and written["mtime"] > 0
    plugin.write_text(str(root / "a.txt"), "alpha")
    plugin.write_text(str(root / "sub" / "c.txt"), "gamma")

    entry = plugin.read_text(str(root / "b.txt"))
    assert entry["content"] == "hello"
    assert entry["name"] == "b.txt"
    assert entry["mtime"] == written["mtime"]

    assert plugin.exists(str(root / "a.txt")) is True
    assert plugin.exists(str(root / "missing.txt")) is False
    st = plugin.stat(str(root / "sub"))
    assert st["is_dir"] is True and st["is_file"] is False
    assert plugin.stat(str(root / "a.txt"))["is_file"] is True
    with pytest.raises(FileNotFoundError):
        plugin.stat(str(root / "missing.txt"))

    top = plugin.read_dir(str(root))
    assert [e["name"] for e in top] == ["a.txt", "b.txt", "sub"]
    all_entries = plugin.read_dir(str(root), recursive=True)
    assert all_entries == sorted(all_entries, key=lambda e: e["path"].lower())
    assert {e["name"] for e in all_entries} == {"a.txt", "b.txt", "sub", "c.txt"}
    limited = plugin.read_dir(str(root), recursive=True, max_entries=2)
    assert len(limited) == 2
    with pytest.raises(ValueError):
        plugin.read_text(str(root / "sub"))


def test_fs_rejects_traversal_absolute_and_symlink_escapes(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("outside-secret", encoding="utf-8")
    plugin = fs(roots=[str(root)])

    for candidate in (str(root / ".." / "outside" / "secret.txt"), str(secret), str(outside)):
        with pytest.raises(PermissionError):
            plugin.read_text(candidate)
        with pytest.raises(PermissionError):
            plugin.stat(candidate)
        with pytest.raises(PermissionError):
            plugin.exists(candidate)
        with pytest.raises(PermissionError):
            plugin.write_text(candidate, "evil")
        with pytest.raises(PermissionError):
            plugin.mkdir(candidate + "-dir")
        with pytest.raises(PermissionError):
            plugin.delete(candidate)

    # Out-of-root symlinks are refused on access and omitted from listings.
    file_link = root / "link-file.txt"
    _symlink(secret, file_link)
    dir_link = root / "link-dir"
    _symlink(outside, dir_link)
    with pytest.raises(PermissionError):
        plugin.read_text(str(file_link))
    with pytest.raises(PermissionError):
        plugin.stat(str(file_link))
    with pytest.raises(PermissionError):
        plugin.read_dir(str(dir_link))
    with pytest.raises(PermissionError):
        plugin.write_text(str(dir_link / "created.txt"), "x")

    listed_names = {e["name"] for e in plugin.read_dir(str(root))}
    assert "link-file.txt" not in listed_names
    assert "link-dir" not in listed_names


def test_fs_max_size_binary_and_invalid_utf8_guards(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    plugin = fs(roots=[str(root)], max_file_bytes=64)

    (root / "big.txt").write_bytes(b"x" * 65)
    with pytest.raises(ValueError, match="too large"):
        plugin.read_text(str(root / "big.txt"))
    with pytest.raises(ValueError, match="too large"):
        plugin.write_text(str(root / "big2.txt"), "y" * 65)
    assert not (root / "big2.txt").exists()

    (root / "bin.dat").write_bytes(b"abc\x00def")
    with pytest.raises(ValueError, match="binary"):
        plugin.read_text(str(root / "bin.dat"))

    (root / "bad-utf8.txt").write_bytes(b"\xff\xfe\xfa")
    with pytest.raises(ValueError, match="UTF-8"):
        plugin.read_text(str(root / "bad-utf8.txt"))
    assert DEFAULT_MAX_FILE_BYTES == 8 * 1024 * 1024


def test_fs_atomic_write_and_expected_mtime_conflict(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    plugin = fs(roots=[str(root)])
    target = root / "note.txt"

    first = plugin.write_text(str(target), "v1")
    mtime1 = first["mtime"]
    second = plugin.write_text(str(target), "v2", expected_mtime=mtime1)
    assert plugin.read_text(str(target))["content"] == "v2"
    assert second["mtime"] >= mtime1

    # External modification changes disk mtime deterministically.
    target.write_text("external", encoding="utf-8")
    external_mtime = second["mtime"] + 100.0
    os.utime(target, (external_mtime, external_mtime))
    with pytest.raises(ValueError, match="changed on disk"):
        plugin.write_text(str(target), "mine", expected_mtime=second["mtime"])
    assert target.read_text(encoding="utf-8") == "external"
    assert not list(root.glob(".pywing-fs-*"))

    with pytest.raises(ValueError, match="changed on disk"):
        plugin.write_text(str(root / "brand-new.txt"), "x", expected_mtime=mtime1)


def test_fs_failed_atomic_write_leaves_no_partial_or_temp_files(
    tmp_path: Path, monkeypatch
) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    plugin = fs(roots=[str(root)])
    target = root / "keep.txt"
    target.write_text("original", encoding="utf-8")

    def fail_replace(_src, _dst):
        raise OSError("simulated atomic replace failure")

    monkeypatch.setattr("pywing.plugins.fs.os.replace", fail_replace)
    with pytest.raises(ValueError, match="could not write file"):
        plugin.write_text(str(target), "new-data")
    assert target.read_text(encoding="utf-8") == "original"
    assert sorted(p.name for p in root.iterdir()) == ["keep.txt"]


def test_fs_capability_flags_and_delete_safety(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    ro = fs(roots=[str(root)], write=False, create_dirs=False)
    with pytest.raises(PermissionError, match="write"):
        ro.write_text(str(root / "x.txt"), "x")
    with pytest.raises(PermissionError, match="create_dirs"):
        ro.mkdir(str(root / "d"))
    with pytest.raises(PermissionError, match="write"):
        ro.write_text(str(root / "new" / "f.txt"), "x", create_parents=True)
    # Writing a new file in an existing directory still works when write=True.
    (root / "x.txt").write_text("seed", encoding="utf-8")
    rw_no_mkdir = fs(roots=[str(root)], create_dirs=False)
    rw_no_mkdir.write_text(str(root / "y.txt"), "ok")
    with pytest.raises(PermissionError, match="create_dirs"):
        rw_no_mkdir.write_text(str(root / "z" / "y.txt"), "ok", create_parents=True)

    # delete is disabled by default.
    default_plugin = fs(roots=[str(root)])
    with pytest.raises(PermissionError, match="delete"):
        default_plugin.delete(str(root / "y.txt"))
    assert (root / "y.txt").exists()

    deleter = fs(roots=[str(root)], delete=True)
    with pytest.raises(PermissionError, match="root"):
        deleter.delete(str(root))
    assert root.exists()
    # Non-recursive delete of non-empty directory refuses without data loss.
    sub = root / "full"
    sub.mkdir()
    (sub / "inner.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError):
        deleter.delete(str(sub))
    assert (sub / "inner.txt").exists()
    deleter.delete(str(sub), recursive=True)
    assert not sub.exists()
    assert deleter.delete(str(root / "y.txt")) == {
        "path": str((root / "y.txt").resolve()),
        "deleted": True,
    }


def test_fs_works_via_mock_runtime_and_config_without_tracebacks(
    tmp_path: Path,
) -> None:
    from pywing import App

    root = tmp_path / "ws"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    # TOML-style config dict options flow into the factory.
    loaded = load_configured_plugins(
        {"fs": {"roots": [str(root)], "delete": False}}
    )
    assert len(loaded) == 1
    app = App(
        base_dir=tmp_path,
        registry=CommandRegistry(),
        plugins=loaded,
        splash=False,
        tray=False,
        debug=False,
    )
    with MockRuntime(app=app) as runtime:
        listed = runtime.invoke("__pywing_plugins", {})
        assert "fs" in listed
        write_reply = runtime.invoke(
            "plugin:fs|write_text",
            {"path": str(root / "hello.txt"), "content": "hi from ipc"},
        )
        read_reply = runtime.invoke(
            "plugin:fs|read_text", {"path": str(root / "hello.txt")}
        )
        assert read_reply["content"] == "hi from ipc"
        assert read_reply["mtime"] == write_reply["mtime"]

        with pytest.raises(MockInvokeError) as excinfo:
            runtime.invoke("plugin:fs|read_text", {"path": str(outside)})
        assert "outside configured fs roots" in str(excinfo.value)
        assert "Traceback" not in str(excinfo.value)

        with pytest.raises(MockInvokeError, match="delete permission is disabled"):
            runtime.invoke(
                "plugin:fs|delete", {"path": str(root / "hello.txt")}
            )
