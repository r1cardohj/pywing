"""展区 7：Splitter / Grid / Stack 三个子实验室。"""

from __future__ import annotations

from common import (
    INK,
    MUTED,
    SOFT_BG,
    btn,
    hint,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

from pywing import Column, Icon, Row, Signal, Text
from pywing.ui import Grid, SegmentedControl, Slider, Splitter, Stack
from pywing.ui.theme import themed

# mode='all' 浮层基于窗口客户区坐标（Stack docstring 说明）；通过真机快照校准锚点。
ALL_STACK_X = 288
ALL_STACK_Y = 520


def _pane(title: str, desc: str, icon: str, bg: object) -> Column:
    return Column(
        Icon(icon, size=22, color=INK),
        Text(title, font_size=14, font_weight=700, color=INK, wrap=True),
        Text(desc, font_size=12, color=MUTED, wrap=True, line_height=18, width="fill"),
        padding=14,
        gap=8,
        align="start",
        width="fill",
        height="fill",
        background=bg,
        radius=10,
    )


def _build_splitter_lab() -> Column:
    ratio_text = Signal("Splitter 实时比例：[0.30, 0.34, 0.36]")
    op_status = Signal("Splitter 状态：就绪（拖动分隔条或点击按钮）")
    saved: dict[str, object] = {}

    sp = Splitter(
        _pane("左侧窗格", "水平三窗格 Splitter 左侧（初始 30%）", "menu", themed("#dbeafe", "#172554")),
        _pane("中间窗格", "中间面板（初始 34%），拖动分隔条调整三栏比例", "list", themed("#dcfce7", "#052e16")),
        _pane("右侧窗格", "水平三窗格 Splitter 右侧（初始 36%），与左/中窗格等高联动", "gear", themed("#f3e8ff", "#3b0764")),
        orientation="horizontal",
        ratios=[0.30, 0.34, 0.36],
        min_sizes=[110.0, 110.0, 120.0],
        handle_size=6.0,
        handle_color=themed("#cbd5e1", "#475569"),
        handle_hover_color="#2563eb",
        on_change=lambda rs: ratio_text.set(f"Splitter 实时比例：[{', '.join(f'{r:.2f}' for r in rs)}]"),
        width="fill",
        height=290,
    )

    def update_ratio_label() -> None:
        rs = sp.ratios
        ratio_text.set(f"Splitter 实时比例：[{', '.join(f'{r:.2f}' for r in rs)}]")

    def save_ratio() -> None:
        saved["state"] = sp.save_state()
        op_status.set(f"Splitter 状态：已保存当前比例 {sp.ratios}")

    def reset_equal() -> None:
        sp.set_ratios([0.34, 0.33, 0.33])
        update_ratio_label()
        op_status.set("Splitter 状态：已重置为等分比例")

    def restore_ratio() -> None:
        state = saved.get("state")
        if state is None:
            op_status.set("Splitter 状态：尚未保存过比例，请先点击「保存当前比例」")
            return
        ok = sp.restore_state(state)  # type: ignore[arg-type]
        update_ratio_label()
        op_status.set(f"Splitter 状态：{'已恢复已存比例' if ok else '恢复失败'} {sp.ratios}")

    return Column(
        Row(
            btn("保存当前比例", save_ratio, height=32, font_size=12),
            neutral_btn("重置等分", reset_equal, height=32, font_size=12),
            btn("恢复已存比例", restore_ratio, height=32, font_size=12, bg="#16a34a"),
            gap=10,
            align="center",
        ),
        sp,
        status_text(ratio_text, color=INK),
        status_text(op_status, color=MUTED),
        hint("提示：也可以用鼠标直接拖拽窗格之间的灰色分隔条（role=separator），比例文本随 on_change 实时刷新。"),
        gap=10,
        width="fill",
    )


def _grid_card(title: str, sub: str, bg: object) -> Column:
    return Column(
        Text(title, font_size=14, font_weight=700, color=INK, wrap=False),
        Text(sub, font_size=11.5, color=MUTED, wrap=False),
        padding=12,
        gap=4,
        radius=10,
        background=bg,
        width="fill",
        height=66,
    )


def _build_grid_lab() -> Column:
    mode = Signal("3")
    bgs = [
        themed("#dbeafe", "#172554"),
        themed("#dcfce7", "#052e16"),
        themed("#fef3c7", "#422006"),
        themed("#ede9fe", "#2e1065"),
        themed("#fce7f3", "#500724"),
        themed("#cffafe", "#083344"),
        themed("#e2e8f0", "#1e293b"),
        themed("#ffedd5", "#431407"),
    ]

    def cells(n: int) -> list[Column]:
        return [_grid_card(f"Grid 单元格 {i + 1}", f"columns={n} 等分轨道", bgs[i % len(bgs)]) for i in range(n * 2)]

    g2 = Grid(*cells(2), columns=2, column_gap=12, row_gap=12, width="fill")
    g3 = Grid(*cells(3), columns=3, column_gap=12, row_gap=12, width="fill")
    g4 = Grid(*cells(4), columns=4, column_gap=12, row_gap=12, width="fill")
    gw = Grid(
        _grid_card("宽列 2fr", "column_weights[0] = 2", bgs[0]),
        _grid_card("窄列 1fr", "column_weights[1] = 1", bgs[1]),
        _grid_card("窄列 1fr", "column_weights[2] = 1", bgs[2]),
        None,
        _grid_card("跨行下方卡片", "第二行首格为 None 占位演示", bgs[3]),
        _grid_card("自动补齐", "Grid 支持 None 空占位", bgs[4]),
        columns=3,
        column_weights=[2.0, 1.0, 1.0],
        column_gap=12,
        row_gap=12,
        width="fill",
    )
    grid_stack = Stack(g2, g3, g4, gw, index=mode.map(lambda m: {"2": 0, "3": 1, "4": 2, "w": 3}.get(m, 1)), mode="single", width="fill")

    return Column(
        Row(
            SegmentedControl(
                mode,
                [("2", "2 列"), ("3", "3 列"), ("4", "4 列"), ("w", "权重 2:1:1")],
                width=360,
                height=30,
            ),
            status_text(mode.map(lambda m: f"Grid 当前模式：{m}（Grid(columns=..., column_weights=...)）"), color=INK),
            gap=14,
            align="center",
            width="fill",
        ),
        grid_stack,
        hint("Grid 支持 column_weights 非等宽轨道与 None 占位单元格；上方使用 Stack(mode='single') 预建 4 套网格实现零重建切换。"),
        gap=12,
        width="fill",
    )


def _build_stack_lab() -> Column:
    s_pages = []
    specs = [
        ("第 1 页 · 概览页", "Stack(mode='single') 只渲染当前可见子页，隐藏页不占据布局空间。", "#dbeafe", "#1e3a8a", "#3b82f6"),
        ("第 2 页 · 详情页", "点击「下一页」「上一页」或调用 stack.set_index(2) 切换。", "#dcfce7", "#14532d", "#22c55e"),
        ("第 3 页 · 总结页", "set_index 对越界索引自动夹取到 [0, count-1]。", "#fef3c7", "#78350f", "#f59e0b"),
    ]
    for title, desc, bg, fg, border in specs:
        s_pages.append(
            Column(
                Text(title, font_size=18, font_weight=700, color=fg, wrap=False),
                Text(desc, font_size=12.5, color=fg, wrap=True, width="fill"),
                padding=18,
                gap=8,
                justify="center",
                width="fill",
                height=118,
                radius=12,
                background=bg,
                border_color=border,
                border_width=1,
            )
        )
    s_single = Stack(*s_pages, index=0, mode="single", width="fill", height=118)

    layer_a = Column(
        Text("Layer 1 · z_index=0", font_size=13.5, font_weight=700, color="#ffffff", wrap=False),
        margin=(0, 0, 0, 0), width=290, height=88, padding=14, radius=12, background="#3b82f6",
    )
    layer_b = Column(
        Text("Layer 2 · z_index=1", font_size=13.5, font_weight=700, color="#ffffff", wrap=False),
        margin=(42, 42, 0, 0), width=290, height=88, padding=14, radius=12, background="#10b981",
    )
    layer_op = Signal(1.0)
    layer_op_text = Signal("100%")
    layer_c = Column(
        Text("Layer 3 · z_index=2（顶层）", font_size=13.5, font_weight=700, color="#1f2937", wrap=False),
        Text("右侧滑块实时调节本层 opacity", font_size=11.5, color="#1f2937", wrap=False),
        margin=(84, 84, 0, 0), width=290, height=88, padding=(14, 12), radius=12, background="#fcd34d",
        opacity=layer_op,
    )
    s_all = Stack(layer_a, layer_b, layer_c, mode="all", width=400, height=178, x=ALL_STACK_X, y=ALL_STACK_Y)

    legend = Column(
        Text("叠放层级说明", font_size=13, font_weight=700, color=INK, wrap=False),
        Row(Column(width=12, height=12, radius=3, background="#3b82f6"), Text("Layer 1：底层卡片", font_size=12, color=MUTED, wrap=False), gap=8, align="center"),
        Row(Column(width=12, height=12, radius=3, background="#10b981"), Text("Layer 2：中层卡片（覆盖底层右下）", font_size=12, color=MUTED, wrap=False), gap=8, align="center"),
        Row(Column(width=12, height=12, radius=3, background="#fcd34d"), Text("Layer 3：顶层卡片（可调透明度）", font_size=12, color=MUTED, wrap=False), gap=8, align="center"),
        gap=8,
        padding=14,
        radius=10,
        background=SOFT_BG,
    )

    single_card = section_card(
        "Stack(mode='single') 页面切换",
        Row(
            neutral_btn("上一页", s_single.previous, height=32, font_size=12),
            btn("下一页", s_single.next, height=32, font_size=12),
            neutral_btn("直达第 3 页", lambda: s_single.set_index(2), height=32, font_size=12),
            status_text(s_single.index_signal.map(lambda i: f"Stack single 当前页码：第 {i + 1} / 3 页"), color=INK),
            gap=10,
            align="center",
            width="fill",
        ),
        s_single,
        gap=10,
        padding=(16, 14),
    )
    anchor_spacer = Column(width=400, height=178, role="stack-all-anchor")
    all_card = section_card(
        "Stack(mode='all') 层叠叠加演示",
        hint("三个 overlay 层按窗口客户区坐标定位（下方 x/y 与左侧锚点对齐），z_index 依次递增；拖动滑块观察顶层透明度。"),
        Row(
            Text("顶层不透明度 Slider：", font_size=12, font_weight=600, color=INK, wrap=False),
            Slider(layer_op, min=0.25, max=1.0, width=220, on_change=lambda v: (layer_op.set(v), layer_op_text.set(f"{int(v * 100)}%"))),
            Text(layer_op_text, font_size=12, color=MUTED, width=44, wrap=False),
            gap=8,
            align="center",
        ),
        Row(anchor_spacer, legend, gap=18, align="start"),
        s_all,
        gap=8,
        padding=(18, 14),
    )
    return Column(single_card, all_card, gap=12, width="fill")


def build_page() -> object:
    lab_sig = Signal("splitter")
    seg = SegmentedControl(
        lab_sig,
        [("splitter", "Splitter 分栏"), ("grid", "Grid 网格"), ("stack", "Stack 堆叠")],
        width=420,
        height=32,
        on_change=lambda v: lab_sig.set(v),
    )
    sub_stack = Stack(
        _build_splitter_lab(),
        _build_grid_lab(),
        _build_stack_lab(),
        index=lab_sig.map(lambda k: {"splitter": 0, "grid": 1, "stack": 2}[k]),
        mode="single",
        width="fill",
    )

    return page_scroll(
        Text(SECTION_META["layout"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["layout"][4]),
        section_card("", seg, sub_stack, gap=14, padding=(14, 18)),
        gap=12,
    )
