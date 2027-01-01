"""展区 2：Action 跨组件联动、Button 样式画廊与 Icon 图标墙。"""

from __future__ import annotations

from common import (
    BTN_NEUTRAL,
    BTN_NEUTRAL_FG,
    INK,
    LINK,
    btn,
    hint,
    label,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META, fav_action, fav_count, fav_enabled, fav_status

from pywing import Button, Column, Icon, Row, Signal, Text
from pywing.ui import Grid, Switch
from pywing.ui.signal import combine
from pywing.ui.theme import current_theme, is_dark_theme, themed

ICONS_24 = [
    "general", "gear", "settings", "search", "bell", "notifications", "moon", "sun",
    "lock", "wifi", "bluetooth", "globe", "drive", "storage", "list", "menu",
    "check", "close", "circle", "dot", "image", "wallpaper", "sound", "speaker",
]


def _icon_tile(name: str, selected: Signal[str]) -> Column:
    bg_binding = combine(
        selected,
        current_theme,
        lambda s, t, n=name: ("#1e3a8a" if is_dark_theme(t) else "#dbeafe") if s == n else "#00000000",
    )
    return Column(
        Icon(name, size=21, color=themed("#334155", "#cbd5e1"), hover_color="#2563eb"),
        Text(name, font_size=10.5, color=INK, wrap=False),
        gap=3,
        padding=(8, 4),
        radius=10,
        background=bg_binding,
        border_color=selected.map(lambda s, n=name: "#3b82f6" if s == n else "#00000000"),
        border_width=1,
        align="center",
        justify="center",
        cursor="pointer",
        on_click=lambda n=name: selected.set(n),
    )


def build_page() -> object:
    button_last = Signal("最近点击：尚未点击样式按钮（试试点击任意按钮）")
    icon_selected = Signal("gear")

    def mark(name: str) -> None:
        button_last.set(f"最近点击按钮：{name}")

    action_card = section_card(
        "Action 跨组件联动实验室",
        hint("同一个 Action 实例同时放入顶部菜单「命令 → 同步收藏」和下方 Button(action=...)：共享 enabled 状态与快捷键 Ctrl+S。"),
        Row(
            Button(action=fav_action, height=38, width=160, background="#2563eb", radius=8, font_weight=600),
            Switch(fav_enabled, label="启用该 Action（菜单项同步变灰）", accent="#22c55e"),
            gap=24,
            align="center",
        ),
        status_text(
            fav_count.map(
                lambda n: f"Action 触发计数：{n} 次（Ctrl+S / 菜单点击 / 按钮点击均计入）"
            )
        ),
        Row(
            label(fav_status),
            label(fav_enabled.map(lambda on: "· 当前启用" if on else "· 当前已禁用")),
            gap=8,
        ),
    )

    primary_row = Row(
        btn("主要 Primary", lambda: mark("主要 Primary"), bg="#2563eb"),
        btn("成功 Success", lambda: mark("成功 Success"), bg="#16a34a"),
        btn("警告 Warning", lambda: mark("警告 Warning"), bg="#d97706"),
        btn("危险 Danger", lambda: mark("危险 Danger"), bg="#dc2626"),
        btn("中性 Neutral", lambda: mark("中性 Neutral"), bg=BTN_NEUTRAL, fg=BTN_NEUTRAL_FG),
        btn("禁用按钮 Disabled", None, bg="#2563eb", enabled=False),
        gap=12,
        align="center",
        width="fill",
        wrap=True,
    )
    variant_row = Row(
        btn("小尺寸 h=28", lambda: mark("小尺寸 h=28"), height=28, font_size=12, width=112),
        btn("标准 h=36", lambda: mark("标准 h=36"), height=36, width=110),
        btn("大号 h=46", lambda: mark("大号 h=46"), height=46, font_size=15, width=110),
        btn("胶囊圆角 20", lambda: mark("胶囊圆角 20"), width=132, radius=20, bg="#0ea5e9"),
        btn(
            "描边幽灵款",
            lambda: mark("描边幽灵款"),
            bg=themed("#ffffff", "#1e293b"),
            fg=LINK,
            width=124,
            border_color="#2563eb",
            border_width=1,
        ),
        btn("阴影按钮", lambda: mark("阴影按钮"), bg="#7c3aed", width=110, shadow=True),
        gap=12,
        align="center",
        width="fill",
        wrap=True,
    )
    gallery_card = section_card(
        "Button 按钮画廊（颜色 · 尺寸 · 圆角 · 描边 · 阴影 · 禁用）",
        primary_row,
        variant_row,
        status_text(button_last),
        gap=12,
    )

    icon_wall = Grid(
        *[_icon_tile(name, icon_selected) for name in ICONS_24],
        columns=8,
        column_gap=10,
        row_gap=10,
        width="fill",
    )
    icon_card = section_card(
        "Icon 内置矢量图标墙（24 个常用图标）",
        hint("点击任意图标卡片查看名称，图标支持 hover_color 悬停变色与 color 主题色绑定。"),
        icon_wall,
        status_text(icon_selected.map(lambda name: f"当前选中图标：Icon(\"{name}\")"), color=LINK),
        gap=10,
    )

    return page_scroll(
        Text(SECTION_META["actions"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["actions"][4]),
        action_card,
        gallery_card,
        icon_card,
    )
