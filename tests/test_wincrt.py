from __future__ import annotations

from pathlib import Path

import pytest

from pywing.fastbuild import wincrt


def test_copy_windows_crt_dlls_from_search_dirs(tmp_path: Path) -> None:
    source = tmp_path / "redist"
    source.mkdir()
    for name in wincrt.VC_RUNTIME_DLLS:
        (source / name).write_bytes(name.encode("ascii"))
    destination = tmp_path / "bin"
    copied = wincrt.copy_windows_crt_dlls(destination, extra_dirs=(source,))
    assert [path.name for path in copied] == list(wincrt.VC_RUNTIME_DLLS)
    for name in wincrt.VC_RUNTIME_DLLS:
        assert (destination / name).read_bytes() == name.encode("ascii")


def test_copy_windows_crt_dlls_missing_raises(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(wincrt, "find_vc_runtime_dll", lambda name, extra_dirs=(): None)
    with pytest.raises(RuntimeError, match="Visual C\\+\\+ Redistributable"):
        wincrt.copy_windows_crt_dlls(tmp_path / "bin")


def test_missing_vc_runtime_dlls_reports_absent_files(
    tmp_path: Path, monkeypatch
) -> None:
    present = tmp_path / "present"
    present.mkdir()
    (present / "vcruntime140.dll").write_bytes(b"vc")
    monkeypatch.setattr(
        wincrt,
        "vc_runtime_search_dirs",
        lambda extra=(): [present],
    )
    missing = wincrt.missing_vc_runtime_dlls()
    assert "msvcp140.dll" in missing
    assert "vcruntime140.dll" not in missing
