from __future__ import annotations

from dataclasses import dataclass

from pywing.ui.protocol import Color


@dataclass(frozen=True)
class Theme:
    window_background: str | Color = "#ffffff"
    surface_background: str | Color = "#ffffff"
    input_background: str | Color = "#ffffff"
    text_primary: str | Color = "#111827"
    text_secondary: str | Color = "#94a3b8"
    accent: str | Color = "#2663eb"
    border: str | Color = "#94a5b8"
    disabled_border: str | Color = "#bfc7d1"
    selection_background: str | Color = "#bfdcff"
    scrollbar_thumb: str | Color = "#737d858c"
    scrollbar_thumb_active: str | Color = "#575e6ad9"
    focus_ring_width: float = 2.0
    border_width: float = 1.0

    @classmethod
    def light(cls) -> Theme:
        return cls()

    @classmethod
    def dark(cls) -> Theme:
        return cls(
            window_background="#0f172a",
            surface_background="#1e293b",
            input_background="#0f172a",
            text_primary="#f1f5f9",
            text_secondary="#94a3b8",
            accent="#3b82f6",
            border="#475569",
            disabled_border="#334155",
            selection_background="#1d4ed880",
            scrollbar_thumb="#64748b99",
            scrollbar_thumb_active="#94a3b8d9",
        )
