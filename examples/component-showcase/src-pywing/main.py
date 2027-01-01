"""pywing 组件展览馆 — 固定左栏导航 + 10 大原生组件展区的主入口。"""

from __future__ import annotations

from common import CARD_BORDER, INK, MUTED, PAGE_BG, SIDEBAR_BG
from page_actions import build_page as build_actions
from page_feedback import build_page as build_feedback
from page_inputs import build_page as build_inputs
from page_layout import build_page as build_layout
from page_media import build_page as build_media
from page_overview import build_page as build_overview
from page_system import build_page as build_system
from page_table import build_page as build_table
from page_toggles import build_page as build_toggles
from page_tree import build_page as build_tree
from state import (
    APP_BOX,
    PAGE_ORDER,
    ROOT_OVERLAYS,
    SECTION_META,
    SIDEBAR_ITEMS,
    dark_mode,
    fav_action,
    nav_actions,
    page_key,
    set_dark,
    theme_signal,
    toast_bottom,
    toast_top,
)

import pywing.ui.protocol as p
from pywing import App, Column, Icon, Menu, MenuItem, NativeView, Row, Text
from pywing.ui import Action, Divider, Sidebar, Stack, Switch

PAGE_BUILDERS = {
    "overview": build_overview,
    "actions": build_actions,
    "inputs": build_inputs,
    "toggles": build_toggles,
    "table": build_table,
    "tree": build_tree,
    "layout": build_layout,
    "feedback": build_feedback,
    "media": build_media,
    "system": build_system,
}


def build_menu() -> Menu:
    dark_action = Action(
        "深色外观",
        id="menu-dark-mode",
        on_trigger=lambda: set_dark(not dark_mode.value),
        checked=dark_mode,
    )
    return Menu(
        items=(
            MenuItem("menu-sections", "展区", submenu=Menu(items=tuple(nav_actions))),
            MenuItem("menu-commands", "命令", submenu=Menu(items=(fav_action,))),
            MenuItem("menu-appearance", "外观", submenu=Menu(items=(dark_action,))),
        )
    )


def _brand_header() -> Column:
    logo = Column(
        Icon("general", size=18, color="#ffffff"),
        width=34,
        height=34,
        radius=9,
        background="#2563eb",
        align="center",
        justify="center",
        flex_shrink=0,
    )
    return Column(
        Row(
            logo,
            Column(
                Text("pywing 组件展览馆", font_size=13.5, font_weight=700, color=INK, wrap=False),
                Text("Component Gallery", font_size=10.5, color=MUTED, wrap=False),
                gap=2,
            ),
            gap=10,
            align="center",
            width="fill",
        ),
        padding=(10, 6, 10, 12),
        width="fill",
    )


def _sidebar_footer() -> Column:
    return Column(
        Text(theme_signal.map(lambda t: "当前主题：Dark 深色" if t is not None and t.window_background == "#0f172a" else "当前主题：Light 浅色"), font_size=11, color=MUTED, wrap=False),
        padding=(12, 8, 12, 10),
        width="fill",
    )


def build_root() -> Row:
    sidebar = Sidebar(
        SIDEBAR_ITEMS,
        value=page_key,
        on_change=lambda key: page_key.set(key),
        header=_brand_header(),
        footer=_sidebar_footer(),
        width=232,
        top_padding=48,
        accent="#2563eb",
        font_size=13,
        item_height=32,
        item_spacing=2,
        background=SIDEBAR_BG,
    )

    title_block = Column(
        Text(page_key.map(lambda k: SECTION_META[k][0]), font_size=14, font_weight=600, color=INK, wrap=False),
        Text(page_key.map(lambda k: f"展区索引：{PAGE_ORDER.index(k) + 1} / {len(PAGE_ORDER)} · 快捷键 Ctrl+{0 if PAGE_ORDER.index(k) == 9 else PAGE_ORDER.index(k) + 1}"), font_size=10.5, color=MUTED, wrap=False),
        gap=1,
        flex_grow=1,
    )
    header_bar = Row(
        title_block,
        Text("快捷键 Ctrl+1~0 切页", font_size=11, color=MUTED, wrap=False),
        Switch(dark_mode, label="深色模式", accent="#3b82f6", on_change=set_dark),
        gap=18,
        align="center",
        width="fill",
        height=54,
        padding=(24, 6, 24, 6),
        flex_shrink=0,
    )

    pages = [PAGE_BUILDERS[key]() for key in PAGE_ORDER]
    stage = Stack(
        *pages,
        index=page_key.map(lambda k: PAGE_ORDER.index(k)),
        mode="single",
        width="fill",
        height="fill",
    )
    for wrapper in stage.page_wrappers:
        wrapper._property(p.PROP_HEIGHT, p.length("fill"))
        wrapper._property(p.PROP_WIDTH, p.length("fill"))

    right_col = Column(
        header_bar,
        Divider(color=CARD_BORDER),
        stage,
        width="fill",
        height="fill",
        flex_grow=1,
        flex_shrink=1,
        flex_basis=0.0,
        gap=0,
        background=PAGE_BG,
    )

    return Row(
        sidebar,
        right_col,
        *ROOT_OVERLAYS,
        toast_bottom,
        toast_top,
        width="fill",
        height="fill",
        gap=0,
        background=PAGE_BG,
    )


def main() -> None:
    app = App(
        title="pywing 组件展览馆",
        width=1320,
        height=880,
        content=NativeView(build_root, theme=theme_signal),
        menu=build_menu(),
        splash=False,
        background="#eef2f7",
    )
    APP_BOX["app"] = app
    app.run()


if __name__ == "__main__":
    main()
