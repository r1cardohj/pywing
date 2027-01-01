"""展览馆共享配色与卡片/排版辅助函数（全部颜色跟随 Light/Dark 主题）。"""

from __future__ import annotations

from collections.abc import Callable

from pywing import Column, Element, Text
from pywing.ui import Button, Card
from pywing.ui.theme import themed

INK = themed("#0f172a", "#f1f5f9")
INK_MID = themed("#334155", "#cbd5e1")
MUTED = themed("#64748b", "#94a3b8")
LINK = themed("#2563eb", "#60a5fa")
PAGE_BG = themed("#eef2f7", "#0b1120")
SIDEBAR_BG = themed("#f7f9fc", "#0f172a")
CARD_BORDER = themed("#e2e8f0", "#334155")
SOFT_BG = themed("#f1f5f9", "#0f172a")
SOFT_BORDER = themed("#e2e8f0", "#334155")
INPUT_BG = themed("#f8fafc", "#0f172a")
BTN_NEUTRAL = themed("#e2e8f0", "#334155")
BTN_NEUTRAL_FG = themed("#0f172a", "#f8fafc")


def hint(text: object, **kwargs: object) -> Text:
    kwargs.setdefault("font_size", 12)
    kwargs.setdefault("color", MUTED)
    kwargs.setdefault("wrap", True)
    kwargs.setdefault("width", "fill")
    return Text(text, **kwargs)  # type: ignore[arg-type]


def label(text: object, **kwargs: object) -> Text:
    kwargs.setdefault("font_size", 13)
    kwargs.setdefault("color", INK_MID)
    kwargs.setdefault("wrap", True)
    return Text(text, **kwargs)  # type: ignore[arg-type]


def status_text(text: object, color: object = LINK, **kwargs: object) -> Text:
    kwargs.setdefault("font_size", 12.5)
    kwargs.setdefault("color", color)
    kwargs.setdefault("wrap", True)
    kwargs.setdefault("width", "fill")
    return Text(text, **kwargs)  # type: ignore[arg-type]


def section_card(
    title: str,
    *children: Element,
    subtitle: str = "",
    gap: float = 12,
    padding: float | tuple[float, ...] = 18,
    width: object = "fill",
    height: object = None,
    on_click: Callable[[], object] | None = None,
) -> Card:
    items: list[Element] = []
    if title:
        items.append(Text(title, font_size=15, font_weight=700, color=INK, wrap=False))
    if subtitle:
        items.append(hint(subtitle))
    items.extend(children)
    return Card(
        *items,
        gap=gap,
        padding=padding,
        radius=14,
        background=themed("#ffffff", "#1e293b"),
        border_color=CARD_BORDER,
        border_width=1,
        width=width,
        height=height,
        on_click=on_click,
    )


def btn(
    text: object,
    on_click: Callable[[], object] | None = None,
    *,
    bg: object = "#2563eb",
    fg: object = "#ffffff",
    height: float = 34,
    width: object = None,
    radius: float = 8,
    font_size: float = 13,
    **kwargs: object,
) -> Button:
    return Button(
        text,  # type: ignore[arg-type]
        on_click=on_click,
        background=bg,  # type: ignore[arg-type]
        color=fg,  # type: ignore[arg-type]
        height=height,
        width=width,
        radius=radius,
        font_size=font_size,
        font_weight=500,
        hover_factor=0.92,
        pressed_factor=0.85,
        disabled_opacity=0.42,
        **kwargs,  # type: ignore[arg-type]
    )


def page_scroll(*children: Element, gap: float = 14) -> Element:
    from pywing import Scroll

    inner = Column(
        *children,
        gap=gap,
        padding=(24, 14, 24, 28),
        width="fill",
    )
    return Scroll(
        inner,
        orientation="vertical",
        width="fill",
        height="fill",
        background=PAGE_BG,
    )


def neutral_btn(
    text: object,
    on_click: Callable[[], object] | None = None,
    **kwargs: object,
) -> Button:
    kwargs.setdefault("bg", BTN_NEUTRAL)
    kwargs.setdefault("fg", BTN_NEUTRAL_FG)
    return btn(text, on_click=on_click, **kwargs)
