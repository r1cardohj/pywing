from __future__ import annotations

from pywing import (
    App,
    Button,
    Column,
    Icon,
    NativeView,
    Row,
    Scroll,
    Signal,
    Text,
    TextInput,
    Theme,
    VirtualList,
)

dark_mode = Signal(False)
editor_text = Signal("pywing-native-ui 光标保持演示")
editor_enabled = Signal(True)
prefix_count = Signal(0)
menu_open = Signal(False)
modal_open = Signal(False)
scroll_y = Signal(0.0)
selected_menu_item = Signal("未选择菜单项")
slider_value = Signal(32)
_slider_drag = {"active": False, "x": 0.0, "value": 0.0}

PARAGRAPH = (
    "这段文字使用 Text(wrap=True, line_height=23) 渲染。引擎现在通过统一文本布局对象"
    "完成断行、测量、绘制和命中计算，窗口或容器宽度变化时会按最终宽度重新折行，"
    "中英文混排、标点与行高都由底层排版引擎处理。"
)

SINGLE_LINE = (
    "这是一段单行省略号示例（ellipsis=True）：内容超出设定宽度后尾部自动截断为 … 而不是硬切半个字"
)


def toggle_theme() -> None:
    dark_mode.update(lambda value: not value)


def add_external_prefix() -> None:
    prefix_count.update(lambda value: value + 1)
    editor_text.update(lambda value: f"[外部#{prefix_count.value}] {value}")


def select_item(name: str) -> None:
    selected_menu_item.set(f"已选择：{name}")
    menu_open.set(False)


def on_slider_pointer(event) -> bool:
    if event.phase == "down":
        _slider_drag["active"] = True
        _slider_drag["x"] = event.x
        _slider_drag["value"] = float(slider_value.value)
        return True
    if event.phase in ("up", "cancel"):
        _slider_drag["active"] = False
        return False
    if event.phase == "move" and _slider_drag.get("active"):
        next_value = round(
            max(0.0, min(100.0, _slider_drag["value"] + (event.x - _slider_drag["x"]) * 0.5))
        )
        slider_value.set(next_value)
        return True
    return False


def on_slider_key(event) -> bool:
    if event.key == 37:  # Left
        slider_value.update(lambda v: max(0, v - 5))
        return True
    if event.key == 39:  # Right
        slider_value.update(lambda v: min(100, v + 5))
        return True
    return False


def on_modal_key(event) -> bool:
    if event.key == 27:  # Escape（从内部输入框冒泡到 Modal 根）
        modal_open.set(False)
        return True
    return False


def icon_cell(name: str, label: str, color: str | None = None) -> Column:
    return Column(
        Icon(name, size=26, color=color),
        Text(label, font_size=12),
        gap=6,
        align="center",
        padding=8,
    )


def card(title: str, *children, height: float | None = None, gap: float = 10) -> Column:
    return Column(
        Text(title, font_size=16, color="#3b82f6"),
        *children,
        gap=gap,
        padding=14,
        width="fill",
        height=height,
        flex_shrink=0,
        border_color="#64748b",
        border_width=1,
        radius=10,
    )


def showcase_view() -> Column:
    menu_button = Button(
        menu_open.map(lambda opened: "收起浮层菜单 ▲" if opened else "展开浮层菜单 ▼"),
        width=210,
        height=38,
        on_click=lambda: menu_open.update(lambda value: not value),
    )
    dropdown_menu = Column(
        Button(
            "Alpha · 点击选择",
            width="fill",
            height=36,
            background="#1e293b",
            border_color="#334155",
            on_click=lambda: select_item("Alpha"),
        ),
        Button(
            "Beta · 覆盖在下层内容之上",
            width="fill",
            height=36,
            background="#1e293b",
            border_color="#334155",
            on_click=lambda: select_item("Beta"),
        ),
        Button(
            "Gamma · 可伸出 Scroll 视口",
            width="fill",
            height=36,
            background="#1e293b",
            border_color="#334155",
            on_click=lambda: select_item("Gamma"),
        ),
        visible=menu_open,
        overlay=True,
        z_index=100,
        anchor=menu_button,
        placement="bottom",
        placement_align="start",
        placement_offset=4,
        width=300,
        padding=6,
        gap=4,
        background="#0f172a",
        border_color="#3b82f6",
        border_width=2,
        radius=8,
    )

    dropdown_anchor = Column(
        menu_button,
        Text(selected_menu_item, font_size=13, color="#64748b"),
        dropdown_menu,
        width="fill",
        height=56,
    )

    modal = Column(
        Column(
            Text("Overlay Modal 弹窗", font_size=20, color="#2563eb"),
            Text(
                "focus_scope 自动聚焦、Tab 焦点锁定在弹窗内、光标闪烁与 I 型鼠标指针；"
                "按 Escape 关闭弹窗并把焦点还给打开按钮。",
                wrap=True,
                line_height=21,
                width=360,
            ),
            TextInput(
                Signal("打开弹窗后自动聚焦我"),
                width=360,
                height=36,
                font_size=14,
            ),
            Row(
                Button(
                    "知道了，关闭",
                    width=150,
                    height=36,
                    on_click=lambda: modal_open.set(False),
                ),
                Button(
                    "切换主题",
                    width=110,
                    height=36,
                    background="#475569",
                    on_click=toggle_theme,
                ),
                gap=10,
            ),
            width=400,
            padding=22,
            gap=14,
            background="#1e293b",
            border_color="#60a5fa",
            border_width=2,
            radius=12,
            on_click=lambda: None,
        ),
        visible=modal_open,
        overlay=True,
        focus_scope=True,
        z_index=200,
        x=0,
        y=0,
        width="fill",
        height="fill",
        background="#0f172a99",
        align="center",
        justify="center",
        on_click=lambda: modal_open.set(False),
        on_key=on_modal_key,
    )

    controlled_list = VirtualList(
        [f"虚拟列表项 #{i + 1}" for i in range(10000)],
        item_height=28,
        height=128,
        width="fill",
        scroll_y=scroll_y,
        child=lambda label: Row(
            Icon("chevron-right", size=14, color="#3b82f6"),
            Text(label, font_size=13),
            gap=6,
            height=28,
            flex_shrink=0,
        ),
        border_color="#64748b",
        border_width=1,
        radius=6,
    )

    left_panel = Column(
        Text("引擎与组件状态", font_size=17),
        Text("1 · 多行折行 / 行高 / 省略", font_size=14, color="#64748b"),
        Text(PARAGRAPH, wrap=True, line_height=23, width=300, font_size=14),
        Text(SINGLE_LINE, ellipsis=True, width=300, font_size=13, color="#64748b"),
        Text("2 · 外部改值保持光标 & 禁用态", font_size=14, color="#64748b"),
        TextInput(
            editor_text,
            width="fill",
            height=38,
            font_size=14,
            enabled=editor_enabled,
        ),
        Row(
            Button(
                "外部插入前缀",
                on_click=add_external_prefix,
                height=32,
                font_size=13,
                flex_grow=1,
            ),
            Button(
                editor_enabled.map(lambda enabled: "禁用输入框" if enabled else "启用输入框"),
                on_click=lambda: editor_enabled.update(lambda value: not value),
                height=32,
                font_size=13,
                width=112,
                background="#64748b",
            ),
            gap=8,
        ),
        Button("始终禁用按钮 (enabled=False)", enabled=False, height=32, font_size=13),
        Text("3 · 原生 VirtualList（10,000 行窗口化）", font_size=14, color="#64748b"),
        Text(
            scroll_y.map(lambda value: f"scroll_y = {value:.0f} DIP（双向同步）"),
            font_size=13,
            color="#2563eb",
        ),
        Row(
            Button("回到顶部", on_click=lambda: scroll_y.set(0), height=32, font_size=13, flex_grow=1),
            Button(
                "滚到底部",
                on_click=lambda: scroll_y.set(10_000_000),
                height=32,
                font_size=13,
                background="#0ea5e9",
                flex_grow=1,
            ),
            gap=8,
        ),
        controlled_list,
        width=336,
        flex_shrink=0,
        padding=14,
        gap=9,
        border_color="#64748b",
        border_width=1,
        radius=12,
    )

    right_panel = Column(
        Row(
            Button("浮层菜单开关", on_click=lambda: menu_open.update(lambda value: not value)),
            Button("打开 Modal", background="#7c3aed", on_click=lambda: modal_open.set(True)),
            Text("点击下方右侧锚点按钮试试", font_size=13, color="#64748b"),
            gap=10,
            align="center",
            width="fill",
        ),
        Scroll(
            Column(
                card(
                    "指针捕获拖拽 · 光标形状 · 方向键控制",
                    Text(slider_value.map(lambda v: f"滑块值：{v}%（按住拖到轨道外也能继续拖）"), font_size=13),
                    Column(
                        Column(
                            width=slider_value.map(lambda v: max(6.0, v * 3.2)),
                            height=20,
                            radius=10,
                            background="#3b82f6",
                        ),
                        width=320,
                        height=20,
                        radius=10,
                        background="#1e293b",
                        cursor="resize-h",
                        focusable=True,
                        on_pointer=on_slider_pointer,
                        on_key=on_slider_key,
                    ),
                    Text("方向键 ←/→ 微调；Tab 可聚焦此轨道", font_size=12, color="#64748b"),
                ),
                card(
                    "图标原语（折线 + 椭圆 + 描边）",
                    Row(
                        icon_cell("check", "check", "#16a34a"),
                        icon_cell("chevron-down", "down"),
                        icon_cell("chevron-up", "up"),
                        icon_cell("chevron-right", "right"),
                        icon_cell("close", "close", "#ef4444"),
                        icon_cell("circle", "circle", "#0ea5e9"),
                        icon_cell("radio", "radio"),
                        gap=10,
                    ),
                    Row(
                        Button("细边框按钮", border_color="#16a34a", border_width=2),
                        Button("粗边框圆角", border_color="#ef4444", border_width=3, radius=14),
                        Button("描边胶囊", border_color="#f59e0b", border_width=2, radius=20),
                        gap=12,
                    ),
                ),
                card(
                    "Overlay 下拉浮层（脱离 Scroll 裁剪）",
                    Text(
                        "展开下方浮层：菜单会盖在下方列表行之上，超出本卡片边界也不会被裁掉。"
                    ),
                    dropdown_anchor,
                    gap=8,
                    height=180,
                ),
                card(
                    "z-index 与受控长列表（在页面中滚动试试）",
                    Text(selected_menu_item, font_size=13, color="#64748b"),
                    *(
                        Row(
                            Text(f"#行 {index + 1} · ", font_size=13, width=70),
                            Text(
                                "z_index/主题色在深色模式下自动适配；外部按钮插入前缀后输入不会跳到行尾",
                                wrap=True,
                                font_size=13,
                                flex_grow=1,
                            ),
                            padding=8,
                            gap=4,
                            border_color="#334155",
                            border_width=1,
                            radius=4,
                        )
                        for index in range(16)
                    ),
                ),
                gap=14,
                padding=4,
                width="fill",
            ),
            width="fill",
            height="fill",
            flex_grow=1,
        ),
        width="fill",
        height="fill",
        flex_grow=1,
        gap=10,
    )

    header = Row(
        Column(
            Text("pywing Native UI 新能力演示", font_size=23),
            Text(
                "主题 token · 统一文本排版 · Overlay 合成层 · 图标/描边原语 · 受控状态",
                font_size=13,
                color="#64748b",
            ),
            gap=4,
        ),
        Row(
            Button(
                dark_mode.map(lambda dark: "切到浅色主题" if dark else "切到深色主题"),
                on_click=toggle_theme,
                background="#475569",
                width=156,
                height=36,
            ),
            gap=8,
            align="center",
        ),
        width="fill",
        justify="space-between",
        align="center",
    )

    root = Column(
        header,
        Row(left_panel, right_panel, gap=14, width="fill", flex_grow=1, align="stretch"),
        modal,
        padding=18,
        gap=14,
        width="fill",
        height="fill",
    )
    return root


if __name__ == "__main__":
    App(
        title="pywing Native UI 新能力演示",
        width=1080,
        height=740,
        content=NativeView(
            showcase_view,
            theme=dark_mode.map(lambda dark: Theme.dark() if dark else Theme.light()),
        ),
        splash=False,
    ).run()
