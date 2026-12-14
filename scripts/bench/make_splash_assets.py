"""Generate the demo splash GIF (a rotating dot spinner) for examples/hello."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / "examples" / "hello" / "public" / "splash.gif"
FRAMES = 10
SIZE = 96
BACKGROUND = (238, 243, 239)  # matches App(background="#eef3ef")
DOT = (31, 107, 69)  # hello's accent green


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames = []
    for i in range(FRAMES):
        image = Image.new("RGB", (SIZE, SIZE), BACKGROUND)
        draw = ImageDraw.Draw(image)
        for j in range(FRAMES):
            angle = 2 * math.pi * j / FRAMES
            x = SIZE / 2 + 30 * math.cos(angle)
            y = SIZE / 2 + 30 * math.sin(angle)
            fade = max(0.12, 1.0 - ((i - j) % FRAMES) / FRAMES)
            color = tuple(int(c * fade) for c in DOT)
            r = 7
            draw.ellipse([x - r, y - r, x + r, y + r], fill=color)
        frames.append(image)

    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=80,
        loop=0,
    )
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes, {FRAMES} frames)")


if __name__ == "__main__":
    main()
