"""Minimal GIF decoder for the native splash animation.

AppKit loads only the first frame of an animated GIF, and ImageIO, which can
decode the rest, lives in the Quartz framework that pywing otherwise does not
need. A splash animation is a small image, so decoding it here keeps packaged
apps free of that framework. Frames come back composited onto the logical
screen as non-premultiplied RGBA; frame delays and loop counts are left to
the caller, which plays the frames at a fixed rate.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

# A splash is a few hundred pixels wide. Refuse anything that would take
# seconds to decode or tens of megabytes to hold.
MAX_PIXELS = 8_000_000


class GifError(ValueError):
    """The data is not a GIF that pywing can decode."""


@dataclass(frozen=True)
class Gif:
    width: int
    height: int
    frames: tuple[bytes, ...]
    """Each frame is ``width * height * 4`` bytes of RGBA."""


def decode_gif(data: bytes) -> Gif:
    """Decode every frame of a GIF87a/GIF89a image."""
    try:
        return _decode(data)
    except (struct.error, IndexError) as error:
        # A header or image descriptor that ends mid-field.
        raise GifError("truncated GIF") from error


def _decode(data: bytes) -> Gif:
    if len(data) < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise GifError("not a GIF file")
    width, height, packed = struct.unpack_from("<HHB", data, 6)
    if width == 0 or height == 0:
        raise GifError("GIF has an empty canvas")

    pos = 13
    palette = b""
    if packed & 0x80:
        pos, palette = _read_palette(data, pos, packed)
    # Like ImageIO, pywing treats the background as transparent, so an uncovered
    # canvas or a frame disposed to the background shows the window color.
    canvas = bytearray(width * height * 4)
    frames: list[bytes] = []
    transparent: int | None = None
    disposal = 0
    while pos < len(data):
        block = data[pos]
        pos += 1
        if block == 0x3B:  # trailer
            break
        if block == 0x21:  # extension
            if pos >= len(data):
                raise GifError("truncated GIF block")
            label = data[pos]
            payload, pos = _read_sub_blocks(data, pos + 1)
            if label == 0xF9 and len(payload) >= 4:
                # Graphic control: how to dispose of this frame, and which
                # palette index is transparent.
                flags = payload[0]
                disposal = (flags >> 2) & 0x07
                transparent = payload[3] if flags & 0x01 else None
            continue
        if block != 0x2C:
            raise GifError(f"unexpected GIF block 0x{block:02x}")

        left, top, frame_width, frame_height, frame_packed = struct.unpack_from(
            "<HHHHB", data, pos
        )
        pos += 9
        frame_palette = palette
        if frame_packed & 0x80:
            pos, frame_palette = _read_palette(data, pos, frame_packed)
        min_code_size = data[pos]
        payload, pos = _read_sub_blocks(data, pos + 1)
        if frame_width == 0 or frame_height == 0:
            continue
        if len(frames) * width * height >= MAX_PIXELS:
            raise GifError("GIF animation is too large")

        pixels = _lzw_decode(payload, min_code_size, frame_width * frame_height)
        previous = bytes(canvas) if disposal == 3 else None
        try:
            _draw(
                canvas,
                width,
                height,
                pixels,
                _colors(frame_palette),
                transparent,
                left,
                top,
                frame_width,
                frame_height,
                bool(frame_packed & 0x40),
            )
        except IndexError:
            raise GifError("pixel index outside the color table") from None
        frames.append(bytes(canvas))
        if disposal == 2:
            _clear(canvas, width, height, left, top, frame_width, frame_height)
        elif disposal == 3 and previous is not None:
            canvas[:] = previous
        transparent = None
        disposal = 0

    if not frames:
        raise GifError("GIF has no frames")
    return Gif(width, height, tuple(frames))


def _read_palette(data: bytes, pos: int, packed: int) -> tuple[int, bytes]:
    size = 3 * (1 << ((packed & 0x07) + 1))
    if pos + size > len(data):
        raise GifError("truncated color table")
    return pos + size, data[pos : pos + size]


def _read_sub_blocks(data: bytes, pos: int) -> tuple[bytes, int]:
    """Read a chain of length-prefixed blocks up to its zero-length end."""
    chunks = []
    while True:
        if pos >= len(data):
            raise GifError("truncated GIF block")
        size = data[pos]
        pos += 1
        if size == 0:
            return b"".join(chunks), pos
        chunks.append(data[pos : pos + size])
        pos += size


def _colors(palette: bytes) -> list[bytes]:
    if not palette:
        raise GifError("GIF has no color table")
    return [palette[i : i + 3] + b"\xff" for i in range(0, len(palette), 3)]


def _interlaced_rows(height: int) -> list[int]:
    rows = []
    for start, step in ((0, 8), (4, 8), (2, 4), (1, 2)):
        rows.extend(range(start, height, step))
    return rows


def _draw(
    canvas: bytearray,
    width: int,
    height: int,
    pixels: bytes,
    colors: list[bytes],
    transparent: int | None,
    left: int,
    top: int,
    frame_width: int,
    frame_height: int,
    interlaced: bool,
) -> None:
    rows = _interlaced_rows(frame_height) if interlaced else range(frame_height)
    for row, y in enumerate(rows):
        target_y = top + y
        if not 0 <= target_y < height:
            continue
        row_pixels = pixels[row * frame_width : (row + 1) * frame_width]
        if transparent is None and left == 0 and len(row_pixels) == width:
            # The whole row is opaque and lines up with the canvas.
            offset = target_y * width * 4
            canvas[offset : offset + width * 4] = b"".join(colors[i] for i in row_pixels)
            continue
        for x, index in enumerate(row_pixels):
            target_x = left + x
            if index == transparent or not 0 <= target_x < width:
                continue
            offset = (target_y * width + target_x) * 4
            canvas[offset : offset + 4] = colors[index]


def _clear(
    canvas: bytearray,
    width: int,
    height: int,
    left: int,
    top: int,
    frame_width: int,
    frame_height: int,
) -> None:
    """Disposal method 2: erase the frame's rectangle to transparent."""
    blank = bytes(frame_width * 4)
    for y in range(top, min(top + frame_height, height)):
        offset = (y * width + left) * 4
        canvas[offset : offset + frame_width * 4] = blank


def _lzw_decode(payload: bytes, min_code_size: int, expected: int) -> bytes:
    """Decode GIF's variable-width LZW stream into ``expected`` palette indexes."""
    if not 1 <= min_code_size <= 11:
        raise GifError(f"invalid LZW code size {min_code_size}")
    clear = 1 << min_code_size
    end = clear + 1
    literals = [bytes([i]) for i in range(clear)]
    table = [*literals, b"", b""]
    code_size = min_code_size + 1
    previous = b""
    out = bytearray()
    bit = 0
    limit = len(payload) * 8
    while bit + code_size <= limit:
        index = bit >> 3
        chunk = int.from_bytes(payload[index : index + 3].ljust(3, b"\0"), "little")
        code = (chunk >> (bit & 7)) & ((1 << code_size) - 1)
        bit += code_size
        if code == clear:
            table = [*literals, b"", b""]
            code_size = min_code_size + 1
            previous = b""
            continue
        if code == end:
            break
        if not previous:
            if code >= clear:
                raise GifError("LZW stream does not start with a literal")
            entry = table[code]
        else:
            if code < len(table):
                entry = table[code]
            elif code == len(table) < 4096:
                entry = previous + previous[:1]  # the code is not in the table yet
            else:
                raise GifError("invalid LZW code")
            if len(table) < 4096:
                table.append(previous + entry[:1])
                # Grow the code width once the next code needs it, as every
                # GIF encoder does after adding entry ``1 << code_size``.
                if len(table) == 1 << code_size and code_size < 12:
                    code_size += 1
        out += entry
        previous = entry
        if len(out) >= expected:
            break
    return bytes(out)
