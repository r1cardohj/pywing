from __future__ import annotations

from pathlib import Path

from pywing.startup_trace import trace


def test_startup_trace_honors_enable_and_output_file(tmp_path: Path, monkeypatch) -> None:
    output = tmp_path / "trace.log"
    monkeypatch.setenv("PYWING_TRACE", "0")
    monkeypatch.setenv("PYWING_TRACE_OUT", str(output))
    trace("disabled")
    assert not output.exists()

    monkeypatch.setenv("PYWING_TRACE", "1")
    trace("bootstrap-test")
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    _timestamp, label = lines[0].split(None, 1)
    assert label == "bootstrap-test"
