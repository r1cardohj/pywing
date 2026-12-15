"""Tests for the pure-Python GIF decoder behind the macOS splash animation."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from pywing.platforms.mac import gif as gif_module
from pywing.platforms.mac.gif import GifError, decode_gif

RED = b"\xff\x00\x00"
GREEN = b"\x00\xff\x00"
BLUE = b"\x00\x00\xff"
CLEAR = b"\x00\x00\x00\x00"


def _lzw_encode(pixels: bytes, min_code_size: int) -> bytes:
    """Encode palette indexes the way GIF encoders do.

    The code width grows one entry later than a naive reading suggests: after
    entry ``1 << width`` has been added, not when the next one is due.
    """
    clear, end = 1 << min_code_size, (1 << min_code_size) + 1
    out = bytearray()
    bits = 0
    bit_count = 0

    def reset() -> tuple[dict[bytes, int], int, int]:
        return {bytes([i]): i for i in range(clear)}, end + 1, min_code_size + 1

    def emit(code: int, size: int) -> None:
        nonlocal bits, bit_count
        bits |= code << bit_count
        bit_count += size
        while bit_count >= 8:
            out.append(bits & 0xFF)
            bits >>= 8
            bit_count -= 8

    table, next_code, code_size = reset()
    emit(clear, code_size)
    current = b""
    for pixel in pixels:
        candidate = current + bytes([pixel])
        if candidate in table:
            current = candidate
            continue
        emit(table[current], code_size)
        if next_code == 4096:
            emit(clear, code_size)
            table, next_code, code_size = reset()
        else:
            table[candidate] = next_code
            next_code += 1
            if next_code > (1 << code_size) and code_size < 12:
                code_size += 1
        current = bytes([pixel])
    emit(table[current], code_size)
    emit(end, code_size)
    if bit_count:
        out.append(bits & 0xFF)
    return bytes(out)


def _table(colors: list[bytes]) -> tuple[bytes, int]:
    """Pad a palette to a power of two; return it with its size bits."""
    size_bits = max(1, (len(colors) - 1).bit_length())
    size = 1 << size_bits
    return b"".join(colors + [b"\x00\x00\x00"] * (size - len(colors))), size_bits - 1


def _gif(frames: list[dict], width: int, height: int, palette: list[bytes]) -> bytes:
    """Build a GIF89a. Each frame dict has ``pixels`` and optional
    ``width``/``height``/``left``/``top``/``disposal``/``transparent``/
    ``palette``/``interlace``."""
    global_table, size_bits = _table(palette)
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", width, height, 0x80 | size_bits, 0, 0)
    out += global_table
    for frame in frames:
        if "disposal" in frame or "transparent" in frame:
            flags = (frame.get("disposal", 0) << 2) | (1 if "transparent" in frame else 0)
            out += bytes([0x21, 0xF9, 4, flags, 0, 0, frame.get("transparent", 0), 0])
        frame_width = frame.get("width", width)
        frame_height = frame.get("height", height)
        packed = 0x40 if frame.get("interlace") else 0
        local = frame.get("palette")
        local_table = b""
        if local is not None:
            local_table, local_bits = _table(local)
            packed |= 0x80 | local_bits
        out += b"\x2c" + struct.pack(
            "<HHHHB",
            frame.get("left", 0),
            frame.get("top", 0),
            frame_width,
            frame_height,
            packed,
        )
        out += local_table
        pixels = frame["pixels"]
        if frame.get("interlace"):
            rows = []
            for start, step in ((0, 8), (4, 8), (2, 4), (1, 2)):
                rows.extend(range(start, frame_height, step))
            pixels = b"".join(
                frame["pixels"][y * frame_width : (y + 1) * frame_width] for y in rows
            )
        min_code_size = frame.get("min_code_size", max(2, size_bits + 1))
        out.append(min_code_size)
        data = _lzw_encode(pixels, min_code_size)
        for start in range(0, len(data), 255):
            chunk = data[start : start + 255]
            out += bytes([len(chunk)]) + chunk
        out.append(0)
    out += b"\x3b"
    return bytes(out)


def _rgba(color: bytes, count: int) -> bytes:
    return (color + b"\xff") * count


def test_decodes_a_single_frame() -> None:
    data = _gif([{"pixels": bytes([0, 1, 1, 0])}], 2, 2, [RED, GREEN])
    gif = decode_gif(data)
    assert (gif.width, gif.height) == (2, 2)
    assert gif.frames == (_rgba(RED, 1) + _rgba(GREEN, 2) + _rgba(RED, 1),)


def test_each_frame_is_drawn_over_the_previous_one() -> None:
    data = _gif(
        [
            {"pixels": bytes([0, 0]), "disposal": 1},
            {"pixels": bytes([1]), "width": 1, "left": 1},
        ],
        2,
        1,
        [RED, GREEN],
    )
    assert decode_gif(data).frames == (_rgba(RED, 2), _rgba(RED, 1) + _rgba(GREEN, 1))


def test_transparent_pixels_leave_the_canvas_alone() -> None:
    data = _gif(
        [
            {"pixels": bytes([0, 0])},
            {"pixels": bytes([1, 1]), "transparent": 1},
        ],
        2,
        1,
        [RED, GREEN],
    )
    assert decode_gif(data).frames[1] == _rgba(RED, 2)


def test_disposal_to_background_clears_the_frame_rectangle() -> None:
    data = _gif(
        [
            {"pixels": bytes([0, 0])},
            {"pixels": bytes([1, 1]), "disposal": 2},
            {"pixels": bytes([2]), "width": 1},
        ],
        2,
        1,
        [RED, GREEN, BLUE],
    )
    assert decode_gif(data).frames[2] == _rgba(BLUE, 1) + CLEAR


def test_disposal_to_previous_restores_the_canvas() -> None:
    data = _gif(
        [
            {"pixels": bytes([0, 0])},
            {"pixels": bytes([1]), "width": 1, "left": 1, "disposal": 3},
            {"pixels": bytes([2]), "width": 1},
        ],
        2,
        1,
        [RED, GREEN, BLUE],
    )
    assert decode_gif(data).frames[2] == _rgba(BLUE, 1) + _rgba(RED, 1)


def test_interlaced_rows_land_in_the_right_place() -> None:
    data = _gif(
        [{"pixels": bytes([0, 1, 2, 3, 0, 1, 2, 3]), "interlace": True}],
        1,
        8,
        [RED, GREEN, BLUE, b"\x00\x00\x00"],
    )
    (frame,) = decode_gif(data).frames
    rows = [frame[i * 4 : i * 4 + 3] for i in range(8)]
    assert rows == [RED, GREEN, BLUE, b"\x00\x00\x00"] * 2


def test_local_color_table_overrides_the_global_one() -> None:
    data = _gif(
        [{"pixels": bytes([0, 1]), "palette": [BLUE, GREEN]}],
        2,
        1,
        [RED, RED],
    )
    assert decode_gif(data).frames == (_rgba(BLUE, 1) + _rgba(GREEN, 1),)


def test_first_frame_smaller_than_the_canvas_leaves_it_transparent() -> None:
    data = _gif([{"pixels": bytes([1]), "width": 1}], 2, 1, [RED, GREEN])
    assert decode_gif(data).frames == (_rgba(GREEN, 1) + CLEAR,)


def test_pixels_outside_the_canvas_are_clipped() -> None:
    data = _gif(
        [{"pixels": bytes([1, 1, 1, 1]), "width": 4, "left": 1}],
        2,
        1,
        [RED, GREEN],
    )
    assert decode_gif(data).frames == (CLEAR + _rgba(GREEN, 1),)


def test_long_runs_grow_the_code_width() -> None:
    # 300 alternating pixels force several LZW code widths and table resets.
    pixels = bytes(i % 2 for i in range(300))
    data = _gif([{"pixels": pixels}], 300, 1, [RED, GREEN])
    frame = decode_gif(data).frames[0]
    assert [frame[i * 4 : i * 4 + 3] for i in range(300)] == [RED, GREEN] * 150


def test_rejects_data_that_is_not_a_gif() -> None:
    with pytest.raises(GifError, match="not a GIF"):
        decode_gif(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)


def test_rejects_a_truncated_gif() -> None:
    data = _gif([{"pixels": bytes([0, 1, 1, 0])}], 2, 2, [RED, GREEN])
    with pytest.raises(GifError, match="truncated"):
        decode_gif(data[: len(data) // 2])


def test_rejects_a_gif_without_frames() -> None:
    with pytest.raises(GifError, match="no frames"):
        decode_gif(b"GIF89a" + struct.pack("<HHBBB", 1, 1, 0, 0, 0) + b"\x3b")


def test_rejects_an_animation_that_is_too_large(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gif_module, "MAX_PIXELS", 8)
    data = _gif([{"pixels": bytes([0, 1, 1, 0])}] * 3, 2, 2, [RED, GREEN])
    with pytest.raises(GifError, match="too large"):
        decode_gif(data)


def test_decodes_the_example_splash() -> None:
    path = Path(__file__).resolve().parents[1] / "examples" / "hello" / "public" / "splash.gif"
    gif = decode_gif(path.read_bytes())
    assert (gif.width, gif.height) == (96, 96)
    assert len(gif.frames) == 10
    assert all(len(frame) == 96 * 96 * 4 for frame in gif.frames)
    assert len(set(gif.frames)) == 10
    # The spinner sits on the example's opaque #eef3ef background.
    assert gif.frames[0][:4] == bytes.fromhex("eef3efff")
