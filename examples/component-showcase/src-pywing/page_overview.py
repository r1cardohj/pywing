"""展区 1：总览展厅（Grid 导览卡 + 快捷键速查）。"""

from __future__ import annotations

from common import (
    CARD_BORDER,
    INK,
    MUTED,
    SOFT_BG,
    hint,
    label,
    page_scroll,
    section_card,
)
from state import SECTION_META, page_key

from pywing import Column, Icon, Row, Text
from pywing.ui import Card, Grid
from pywing.ui.theme import themed

TILE_SPECS = [
    ("actions", "Action 与图标", "gear", "#ef4444"),
    ("inputs", "文本与编辑器", "list", "#0ea5e9"),
    ("toggles", "开关与选择", "check", "#22c55e"),
    ("table", "数据表格 Table", "menu", "#8b5cf6"),
    ("tree", "树形目录", "drive", "#f59e0b"),
    ("layout", "布局三剑客", "display", "#06b6d4"),
    ("feedback", "弹窗与反馈", "bell", "#ec4899"),
    ("media", "富文本与图片", "image", "#14b8a6"),
    ("system", "系统与外观", "sun", "#f97316"),
]


def _nav_tile(key: str, title: str, icon: str, color: str) -> Card:
    badge = Column(
        Icon(icon, size=17, color="#ffffff"),
        width=32,
        height=32,
        radius=8,
        background=color,
        align="center",
        justify="center",
        flex_shrink=0,
    )
    body = Column(
        Text(title, font_size=14, font_weight=600, color=INK, wrap=False),
        Text(SECTION_META[key][4], font_size=11.5, color=MUTED, wrap=True, line_height=16, width="fill"),
        gap=3,
        flex_grow=1,
    )
    return Card(
        Row(
            badge,
            body,
            Icon("chevron-right", size=14, color=MUTED, flex_shrink=0),
            gap=10,
            align="center",
            width="fill",
        ),
        on_click=lambda k=key: page_key.set(k),
        padding=(12, 14),
        radius=12,
        background=themed("#ffffff", "#1e293b"),
        border_color=CARD_BORDER,
        border_width=1,
        width="fill",
    )


def _keycap(text: str) -> Column:
    return Column(
        Text(text, font_size=11.5, font_weight=600, color=INK, font_family="Menlo", wrap=False),
        padding=(5, 9),
        radius=6,
        background=SOFT_BG,
        border_color=CARD_BORDER,
        border_width=1,
        align="center",
    )


def build_page() -> object:
    hero_icon = Column(
        Icon("general", size=30, color="#ffffff"),
        width=58,
        height=58,
        radius=14,
        background="#2563eb",
        align="center",
        justify="center",
        flex_shrink=0,
    )
    hero = section_card(
        "",
        Row(
            hero_icon,
            Column(
                Text(
                    SECTION_META["overview"][0],
                    font_size=24,
                    font_weight=700,
                    color=INK,
                    wrap=False,
                ),
                hint("纯 Python 原生自绘 UI · 10 大固定展区 · 所有控件均可实时点击、输入与联动"),
                Row(
                    Text("✦ 10 个交互展区", font_size=12, font_weight=600, color=themed("#2563eb", "#60a5fa"), wrap=False),
                    Text("·", font_size=12, color=MUTED, wrap=False),
                    Text("✦ Light / Dark 双主题", font_size=12, font_weight=600, color=themed("#16a34a", "#4ade80"), wrap=False),
                    Text("·", font_size=12, color=MUTED, wrap=False),
                    Text("✦ 菜单 Action 快捷键", font_size=12, font_weight=600, color=themed("#9333ea", "#c084fc"), wrap=False),
                    gap=8,
                    align="center",
                ),
                gap=6,
                flex_grow=1,
            ),
            gap=16,
            align="center",
            width="fill",
        ),
        padding=(18, 20),
        gap=0,
    )

    shortcuts = Grid(
        Row(_keycap("Ctrl+1~9, 0"), label("切换十大展区（菜单「展区」）"), gap=10, align="center"),
        Row(_keycap("Ctrl+S"), label("触发「同步收藏」Action"), gap=10, align="center"),
        Row(_keycap("Ctrl+Enter"), label("TextArea 触发提交回调（on_submit）"), gap=10, align="center"),
        Row(_keycap("Esc"), label("关闭弹窗 / 下拉 / 取消编辑"), gap=10, align="center"),
        columns=2,
        column_gap=20,
        row_gap=10,
        width="fill",
    )

    cards = Grid(
        *[_nav_tile(k, title, icon, color) for k, title, icon, color in TILE_SPECS],
        columns=3,
        column_gap=14,
        row_gap=14,
        width="fill",
    )

    return page_scroll(
        hero,
        section_card(
            "九大组件展区导览",
            hint("点击任意导览卡片立即跳转（卡片本身使用 Card(on_click=...) + Grid(columns=3) 构建）"),
            cards,
            gap=10,
            padding=(16, 18),
        ),
        section_card("快捷键速查", shortcuts, gap=10, padding=(16, 18)),
    )
