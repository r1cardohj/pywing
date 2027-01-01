from __future__ import annotations

import math
import struct
import sys
import time
import zlib
from pathlib import Path

import pytest

from pywing.host.launcher import ensure_host_exe
from pywing.testing import launch

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "native-primitives"

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="Metal rendering requires macOS"
)


def _rgb(path: Path) -> tuple[int, int, bytes]:
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    offset = 8
    compressed: list[bytes] = []
    width = height = 0
    while offset < len(data):
        size = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4 : offset + 8]
        payload = data[offset + 8 : offset + 8 + size]
        offset += size + 12
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack_from(">IIBB", payload)
            assert (depth, color) == (8, 2)
        elif kind == b"IDAT":
            compressed.append(payload)
    raw = zlib.decompress(b"".join(compressed))
    stride = width * 3
    rows = bytearray(width * height * 3)
    for y in range(height):
        start = y * (stride + 1)
        assert raw[start] == 0
        rows[y * stride : (y + 1) * stride] = raw[start + 1 : start + 1 + stride]
    return width, height, bytes(rows)


def _count_dark(width: int, pixels: bytes, y0: int, y1: int) -> int:
    count = 0
    for y in range(y0, y1):
        row = pixels[y * width * 3 : (y + 1) * width * 3]
        count += sum(
            1
            for x in range(70, width - 70)
            if min(row[x * 3 : x * 3 + 3]) < 240
        )
    return count


def _color_positions(
    width: int, height: int, pixels: bytes, rgb: tuple[int, int, int]
) -> list[tuple[int, int]]:
    target = bytes(rgb)
    return [
        (x, y)
        for y in range(height)
        for x in range(width)
        if pixels[(y * width + x) * 3 : (y * width + x + 1) * 3] == target
    ]


def test_image_and_rich_text_render_pixels(tmp_path: Path) -> None:
    with launch(
        executable=ensure_host_exe(),
        args=["--path", str(EXAMPLE)],
        startup_timeout=40,
    ) as app:
        app.click("Image 位图")
        image_path = app.screenshot(tmp_path / "image.png")
        width, height, pixels = _rgb(image_path)
        assert _count_dark(width, pixels, 400, 600) > 5000

        app.click("pywing 吉祥物")
        mascot_path = app.screenshot(tmp_path / "mascot.png")
        assert mascot_path.read_bytes() != image_path.read_bytes()

        app.click("富文本与排版")
        rich_path = app.screenshot(tmp_path / "rich.png")
        width, height, pixels = _rgb(rich_path)
        magenta = _color_positions(width, height, pixels, (0xBE, 0x18, 0x5D))
        assert magenta, "RichText span color was not rendered"
        assert min(y for _x, y in magenta) < height * 0.4


def _assert_circle(path: Path, bounds: dict, kind: str, window_width: int) -> None:
    width, _height, pixels = _rgb(path)
    scale = width / window_width
    center_x = (bounds["x"] + bounds["width"] / 2) * scale
    center_y = (bounds["y"] + bounds["height"] / 2) * scale
    radius = bounds["width"] * scale / 2

    def xs_at(y: int) -> list[int]:
        row = pixels[y * width * 3 : (y + 1) * width * 3]
        xs = []
        for x in range(math.floor(center_x - radius), math.ceil(center_x + radius)):
            r, g, b = row[x * 3 : x * 3 + 3]
            if kind == "blue" and b > 170 and g > 70 and r < 120 and b > g + 40:
                xs.append(x)
            if kind == "green" and g > 80 and g > r + 30 and g > b:
                xs.append(x)
        return xs

    top_y = math.ceil(bounds["y"] * scale + 1)
    top_xs = xs_at(top_y)
    assert top_xs, "a full circle must reach the top of its bounds"
    top_expected_half = math.sqrt(radius * radius - (center_y - top_y) ** 2)
    top_actual_half = (max(top_xs) - min(top_xs) + 1) / 2
    assert top_actual_half <= top_expected_half + 6

    y = math.ceil(bounds["y"] * scale + 8)
    xs = xs_at(y)
    assert xs
    expected_half = math.sqrt(radius * radius - (center_y - y) ** 2)
    actual_half = (max(xs) - min(xs) + 1) / 2
    assert actual_half == pytest.approx(expected_half, abs=4)
    assert (min(xs) + max(xs)) / 2 == pytest.approx(center_x, abs=2)


def test_image_radius_half_is_circle(tmp_path: Path) -> None:
    with launch(
        executable=ensure_host_exe(),
        args=["--path", str(EXAMPLE)],
        startup_timeout=40,
    ) as app:
        app.click("Image 位图")
        window_width = app.windows()[0]["bounds"]["width"]
        raw = app._call("snapshot", {"full": True, "interactive": False})
        images = [entry for entry in raw["entries"] if entry.get("role") == "image"]
        bounds = images[2]["bounds"]
        path = app.screenshot(tmp_path / "blue-circle.png")
        _assert_circle(path, bounds, "blue", window_width)

        app.click("窗口图标")
        path = app.screenshot(tmp_path / "green-circle.png")
        _assert_circle(path, bounds, "green", window_width)


def test_indeterminate_progress_moves_between_frames(tmp_path: Path) -> None:
    with launch(
        executable=ensure_host_exe(),
        args=["--path", str(EXAMPLE)],
        startup_timeout=40,
    ) as app:
        app.click("ProgressBar 进度条")
        centers: list[int] = []
        for index in range(8):
            raw = app._call("snapshot", {"full": True, "interactive": False})
            bars = [
                entry for entry in raw["entries"]
                if entry.get("role") == "progressbar"
                and entry.get("numeric_value") == -1
            ]
            assert bars
            bounds = bars[0]["bounds"]
            path = app.screenshot(tmp_path / f"progress-{index}.png")
            width, _height, pixels = _rgb(path)
            window_width = float(app.windows()[0]["bounds"]["width"])
            scale = width / window_width
            y0 = max(0, math.floor((float(bounds["y"]) - 2.0) * scale))
            y1 = min(len(pixels) // (width * 3), math.ceil((float(bounds["y"]) + float(bounds["height"]) + 2.0) * scale))
            xs: list[int] = []
            for y in range(y0, y1):
                row = pixels[y * width * 3 : (y + 1) * width * 3]
                for x in range(width):
                    r, g, b = row[x * 3 : x * 3 + 3]
                    if b > 170 and g > 70 and r < 120 and b > g + 40:
                        xs.append(x)
            assert xs, f"no blue progressbar pixels in y band {y0}..{y1}"
            centers.append(round((min(xs) + max(xs)) / 2))
            time.sleep(0.08)
        assert len(set(centers)) >= 3, centers
