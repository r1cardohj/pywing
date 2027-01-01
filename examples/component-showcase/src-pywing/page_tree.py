"""展区 6：TreeView / TreeNode 多级展开、选择与详情面板联动。"""

from __future__ import annotations

from common import (
    CARD_BORDER,
    INK,
    SOFT_BG,
    hint,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

import pywing.ui.protocol as p
from pywing import Column, Row, Signal, Text
from pywing.ui import TreeNode, TreeView
from pywing.ui.signal import combine
from pywing.ui.theme import current_theme, is_dark_theme


def _n(label: str, key: str, size: str, children: list[TreeNode] | None = None) -> TreeNode:
    return TreeNode(
        label,
        key=key,
        data={"kind": "目录" if children else "文件", "size": size},
        children=children or [],
    )


NODES = [
    _n("src-pywing 源码目录", "src", "12 KB", [
        _n("main.py", "src-main", "6.2 KB"),
        _n("components 组件库", "src-comp", "48 KB", [
            _n("action.py", "src-comp-action", "4.1 KB"),
            _n("table.py", "src-comp-table", "28.4 KB"),
            _n("tree.py", "src-comp-tree", "15.6 KB"),
            _n("textarea.py", "src-comp-textarea", "9.8 KB"),
            _n("widgets 子控件", "src-comp-w", "16 KB", [
                _n("button.py", "src-comp-w-btn", "7.0 KB"),
                _n("slider.py", "src-comp-w-slider", "5.4 KB"),
            ]),
        ]),
        _n("assets 资源", "src-assets", "64 KB", [
            _n("logo.png", "src-assets-logo", "22 KB"),
            _n("banner.png", "src-assets-banner", "40 KB"),
        ]),
    ]),
    _n("native 原生引擎", "native", "320 KB", [
        _n("host 平台宿主", "native-host", "180 KB", [
            _n("host_mac.mm", "native-host-mac", "64 KB"),
            _n("host_win.cpp", "native-host-win", "72 KB"),
        ]),
        _n("ui 自绘渲染器", "native-ui", "140 KB", [
            _n("metal_renderer.mm", "native-ui-metal", "88 KB"),
            _n("skia_canvas.cpp", "native-ui-skia", "50 KB"),
        ]),
    ]),
    _n("docs 文档中心", "docs", "36 KB", [
        _n("api.md", "docs-api", "18 KB"),
        _n("zh 中文文档", "docs-zh", "18 KB", [
            _n("index.md", "docs-zh-index", "8 KB"),
            _n("guide.md", "docs-zh-guide", "10 KB"),
        ]),
    ]),
    _n("tests 测试套件", "tests", "44 KB", [
        _n("test_table_tree.py", "tests-tt", "12 KB"),
        _n("test_textarea.py", "tests-ta", "14 KB"),
        _n("test_layout.py", "tests-lay", "11 KB"),
    ]),
]


def count_nodes(nodes: list[TreeNode]) -> int:
    return sum(1 + count_nodes(n.children) for n in nodes)


TOTAL_NODES = count_nodes(NODES)


def build_page() -> object:
    detail_title = Signal("尚未选中节点")
    detail_body = Signal("点击左侧任意目录或文件节点，这里将展示 TreeNode 的 label / key / data / 子节点数等属性。")
    activate_log = Signal("双击激活日志：尚未双击节点（on_activate）")

    def on_select(node: TreeNode) -> None:
        detail_title.set(f"当前选中：{node.label}")
        info = node.data or {}
        depth = str(node.key).count("-") + 1 if node.key is not None else 1
        detail_body.set(
            f"key = {node.key}\n"
            f"类型 = {info.get('kind', '-')} · 大小 = {info.get('size', '-')} · 层级深度 = {depth}\n"
            f"直接子节点数 = {len(node.children)} · data = {info}"
        )

    tree = TreeView(
        NODES,
        row_height=30,
        indent=20,
        height=420,
        width="fill",
        expand_all=True,
        on_select=on_select,
        on_activate=lambda node: activate_log.set(f"双击激活（on_activate）：{node.label}（key={node.key}）"),
    )

    orig_tree_child = tree.list.child

    def themed_tree_child(item):
        row = orig_tree_child(item)
        bg = combine(
            tree.selected_key,
            current_theme,
            lambda sel, theme, k=item.node.key: (
                ("#1e3a8a" if is_dark_theme(theme) else "#dbeafe")
                if sel == k
                else ("#0f172a" if is_dark_theme(theme) else "#ffffff")
            ),
        )
        row._property(p.PROP_BACKGROUND, bg)
        return row

    tree.list.child = themed_tree_child

    detail_panel = Column(
        Text(detail_title, font_size=15, font_weight=700, color=INK, wrap=True, width="fill"),
        Text(detail_body, font_size=12.5, color=INK, wrap=True, line_height=21, width="fill"),
        Column(
            Text("node.data 示例说明", font_size=12, font_weight=600, color=INK, wrap=False),
            hint("每个 TreeNode 可挂载任意业务数据 data（字典/对象），选中后在此读取展示。"),
            padding=12,
            radius=10,
            background=SOFT_BG,
            width="fill",
            gap=6,
        ),
        status_text(activate_log, color=INK),
        gap=14,
        width="fill",
    )

    toolbar = Row(
        neutral_btn("全部展开", lambda: tree.expand_all(), height=32, font_size=12),
        neutral_btn("全部收起", lambda: tree.collapse_all(), height=32, font_size=12),
        neutral_btn("展开源码目录", lambda: tree.expand("src"), height=32, font_size=12),
        neutral_btn("重置选择", lambda: tree.set_selected(None), height=32, font_size=12),
        hint(f"全树共 {TOTAL_NODES} 个节点"),
        gap=8,
        align="center",
        width="fill",
    )

    return page_scroll(
        Text(SECTION_META["tree"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["tree"][4]),
        section_card(
            "TreeView 文件系统目录树",
            toolbar,
            Row(
                Column(tree, width=None, height=446, padding=6, background=SOFT_BG, border_color=CARD_BORDER, border_width=1, radius=10, flex_grow=1, flex_shrink=1, flex_basis=0.0),
                Column(detail_panel, width=360, padding=14, background=SOFT_BG, border_color=CARD_BORDER, border_width=1, radius=10, flex_shrink=0),
                gap=14,
                width="fill",
                align="start",
            ),
            status_text(tree._flat_signal.map(lambda rows: f"TreeView 可见节点计数：{len(rows)} / {TOTAL_NODES}"), color=INK),
            gap=12,
            padding=(14, 18),
        ),
        gap=12,
    )
