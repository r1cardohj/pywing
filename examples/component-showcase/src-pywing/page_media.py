"""展区 9：RichText 富文本、Image 圆角与透明度、VirtualList 10 万行虚拟列表。"""

from __future__ import annotations

from pathlib import Path

from common import (
    CARD_BORDER,
    INK,
    MUTED,
    btn,
    hint,
    label,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

from pywing import Column, Row, Signal, Text
from pywing.ui import Divider, Image, RichText, Slider, VirtualList
from pywing.ui.theme import themed

ASSET_PNG = str(Path(__file__).resolve().parents[1] / "assets" / "showcase_art.png")

RICH_SPANS = [
    {"text": "RichText 支持同一段落内的", "size": 15, "weight": 400},
    {"text": "多字号与粗细混排", "size": 18, "weight": 700, "color": "#2563eb"},
    {"text": "、彩色强调（", "size": 15, "weight": 400},
    {"text": "红 #dc2626", "size": 14, "weight": 600, "color": "#dc2626"},
    {"text": " / ", "size": 14},
    {"text": "绿 #16a34a", "size": 14, "weight": 600, "color": "#16a34a"},
    {"text": " / ", "size": 14},
    {"text": "紫 #9333ea", "size": 14, "weight": 600, "color": "#9333ea"},
    {"text": "）、等宽代码 ", "size": 15, "weight": 400},
    {"text": "pywing.ui.RichText(spans)", "size": 13, "family": "Menlo", "color": "#db2777"},
    {"text": " 与连续自动折行。整段文字参与同一个原生文本布局引擎排版，不是按块拼接。", "size": 15, "weight": 400},
]


def build_page() -> object:
    img_opacity = Signal(1.0)
    img_op_text = Signal("图片不透明度：100%")
    vl_scroll = Signal(0.0)
    vl_offset = Signal("当前滚动偏移：0 px")
    vl_status = Signal("VirtualList 跳转状态：就绪（100,000 行数据，仅实例化可视区域附近行）")

    def render_row(i: int) -> Row:
        bg = themed("#f8fafc", "#172033") if i % 2 else themed("#ffffff", "#1e293b")
        return Row(
            Text(f"#{i + 1:06d}", font_family="Menlo", font_size=12, color=MUTED, width=74, wrap=False),
            Text(f"VirtualList 虚拟行项目 {i + 1}", font_size=12.5, font_weight=500, color=INK, wrap=False),
            Text("恒定行高 34pt · 原生窗口化裁剪", font_size=11, color=MUTED, wrap=False),
            gap=14,
            align="center",
            padding=(10, 0),
            width="fill",
            height=32,
            background=bg,
        )

    def jump_mid() -> None:
        vl_scroll.set(49999 * 34)
        vl_offset.set(f"当前滚动偏移：{49999 * 34} px")
        vl_status.set(f"VirtualList 跳转状态：已跳转到第 50,000 行（scroll_y = {49999 * 34} px）")

    def jump_top() -> None:
        vl_scroll.set(0.0)
        vl_offset.set("当前滚动偏移：0 px")
        vl_status.set("VirtualList 跳转状态：已回到第 1 行（顶部，scroll_y = 0 px）")

    rich_card = section_card(
        "RichText 富文本与 Text 排版",
        RichText(
            RICH_SPANS,
            font_size=15,
            line_height=24,
            wrap=True,
            selectable=True,
            width="fill",
            color=INK,
        ),
        hint("上方 RichText 设置 selectable=True，可用鼠标直接拖选文字并 Ctrl+C 复制。"),
        Divider(color=CARD_BORDER, margin=(4, 0)),
        Text("常规 Text 段落支持 wrap=True 自动换行，适合说明文字、段落与表单提示。", font_size=13, color=INK, wrap=True, width="fill", line_height=20),
        Text("这是一段开启 ellipsis=True 的单行省略号文本示例：当内容超出卡片宽度时会自动以省略号收尾而不会换行撑高布局。", font_size=12.5, color=MUTED, ellipsis=True, wrap=False, width="fill"),
        gap=10,
        width=512,
    )

    img_card = section_card(
        "Image 位图图片（圆角 / 圆形裁剪 / 动态透明度）",
        Column(
            Image(ASSET_PNG, width=336, height=189, radius=14, opacity=img_opacity),
            width="fill",
            align="center",
        ),
        Row(
            Image(ASSET_PNG, width=54, height=54, radius=27, flex_shrink=0),
            Image(ASSET_PNG, width=60, height=60, radius=14, flex_shrink=0),
            Column(
                hint("滑块实时调整 opacity："),
                Slider(img_opacity, min=0.2, max=1.0, width=210, on_change=lambda v: img_op_text.set(f"图片不透明度：{v * 100:.0f}%")),
                label(img_op_text),
                gap=2,
                width="fill",
            ),
            gap=10,
            align="center",
            width="fill",
        ),
        hint("大图展示 assets/showcase_art.png（480×270 RGB PNG 插画），圆形头像 radius=width/2。"),
        gap=8,
        width=512,
    )

    vlist_card = section_card(
        "VirtualList 10 万行窗口化虚拟列表",
        Row(
            btn("跳到第 50,000 行", jump_mid, height=32, font_size=12, bg="#0ea5e9"),
            neutral_btn("回到顶部", jump_top, height=32, font_size=12),
            Text(vl_offset, font_size=12, color=MUTED, wrap=False),
            hint("也可以直接用鼠标滚轮滚动列表"),
            gap=12,
            align="center",
            width="fill",
        ),
        VirtualList(
            range(100000),
            item_height=34,
            child=render_row,
            height=248,
            width="fill",
            scroll_y=vl_scroll,
            on_scroll=lambda ev: vl_offset.set(f"当前滚动偏移：{ev.y:.0f} px"),
            background=themed("#ffffff", "#1e293b"),
            border_color=CARD_BORDER,
            border_width=1,
            radius=10,
        ),
        status_text(vl_status, color=INK),
        gap=10,
        padding=(14, 18),
    )

    return page_scroll(
        Text(SECTION_META["media"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["media"][4]),
        Row(rich_card, img_card, gap=16, width="fill", align="start"),
        vlist_card,
        gap=12,
    )
