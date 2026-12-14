"""Configuration for the native (pre-WebView) startup splash."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SplashOptions:
    """Native splash shown until the web view is ready.

    ``image`` is a static logo (PNG/BMP/JPEG, or a GIF's first frame).
    ``animation`` is a GIF played frame by frame (GDI+ on a WM_TIMER on
    Windows, decoded in Python and stepped by an NSTimer on macOS); frames
    advance at a fixed ``animation_fps`` rather than the GIF's own per-frame
    delays. Both are optional and can be combined with text.
    """

    text: str | None = None  # defaults to the window title
    subtitle: str | None = "Loading…"  # None hides the subtitle
    image: str | Path | None = None
    animation: str | Path | None = None
    animation_fps: float = 12.0

    @property
    def image_path(self) -> Path | None:
        return Path(self.image) if self.image else None

    @property
    def animation_path(self) -> Path | None:
        return Path(self.animation) if self.animation else None

    @property
    def frame_interval_ms(self) -> int:
        fps = self.animation_fps if self.animation_fps > 0 else 12.0
        return max(16, int(round(1000.0 / fps)))
