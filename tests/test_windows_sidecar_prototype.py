from __future__ import annotations

import importlib.util
import json
import struct
from pathlib import Path

import pytest

SIDECAR_PATH = (
    Path(__file__).parents[1]
    / "prototype"
    / "windows-sidecar"
    / "sidecar.py"
)
SPEC = importlib.util.spec_from_file_location("pywing_sidecar_prototype", SIDECAR_PATH)
assert SPEC is not None and SPEC.loader is not None
sidecar = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sidecar)


class FragmentedReader:
    def __init__(self, payload: bytes, fragment_size: int) -> None:
        self.payload = payload
        self.fragment_size = fragment_size
        self.offset = 0

    def read(self, size: int) -> bytes:
        if self.offset >= len(self.payload):
            return b""
        count = min(size, self.fragment_size)
        chunk = self.payload[self.offset : self.offset + count]
        self.offset += count
        return chunk


def test_encode_frame_uses_little_endian_length_and_utf8_json() -> None:
    frame = sidecar._encode_frame({"result": "你好", "ok": True})
    size = struct.unpack("<I", frame[:4])[0]
    payload = frame[4:]

    assert size == len(payload)
    assert json.loads(payload) == {"result": "你好", "ok": True}
    assert "你好".encode("utf-8") in payload


def test_read_exact_handles_fragmented_reads() -> None:
    reader = FragmentedReader(b"abcdefghij", fragment_size=3)

    assert sidecar._read_exact(reader, 10) == b"abcdefghij"
    assert sidecar._read_exact(reader, 1) is None


@pytest.mark.parametrize("missing", [1, 4, 9])
def test_read_exact_rejects_truncated_frames(missing: int) -> None:
    reader = FragmentedReader(b"abcdefghij"[:-missing], fragment_size=2)

    assert sidecar._read_exact(reader, 10) is None
