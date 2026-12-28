from __future__ import annotations

from pywing import (
    App,
    Button,
    Column,
    For,
    NativeView,
    Row,
    Scroll,
    Show,
    Signal,
    Text,
    TextInput,
)

name = Signal("")
greeting = Signal("在左侧输入名字后回车或点击「问候」，支持中文输入法。")
counter = Signal(0)
show_panel = Signal(True)
items = Signal(
    [{"id": index, "title": f"组件示例条目 #{index}"} for index in range(1, 13)]
)


def next_id() -> int:
    values = [int(item["id"]) for item in items.value]
    return max(values, default=0) + 1


def add_item() -> None:
    index = next_id()
    items.update(
        lambda current: [*current, {"id": index, "title": f"组件示例条目 #{index}"}]
    )


def remove_item(item_id: int) -> None:
    items.update(lambda current: [item for item in current if item["id"] != item_id])


def remove_first() -> None:
    items.update(lambda current: current[1:])


def reset_items() -> None:
    items.set(
        [{"id": index, "title": f"组件示例条目 #{index}"} for index in range(1, 13)]
    )


def greet() -> None:
    value = name.value.strip()
    greeting.set(f"你好，{value}！" if value else "你好！请先输入名字，或者直接回车。")


def clear_name() -> None:
    name.set("")
    greeting.set("已清空 TextInput。")


def toggle_panel() -> None:
    show_panel.update(lambda value: not value)


def item_row(item: dict) -> Row:
    item_id = int(item["id"])
    return Row(
        Text(f"#{item_id}  {item['title']}", font_size=14, color="#1e293b", flex_grow=1, flex_shrink=1),
        Button(
            "删除",
            width=56,
            height=28,
            flex_shrink=0,
            background="#ef4444",
            on_click=lambda iid=item_id: remove_item(iid),
        ),
        padding=8,
        background="#f8fafc",
        align="center",
        gap=8,
        width="fill",
    )


def gallery_view() -> Column:
    left_card = Column(
        Text("TextInput / Button / Signal", font_size=18, color="#0f172a"),
        TextInput(
            name,
            placeholder="输入名字（支持中文拼音组字）",
            on_submit=greet,
            width="fill",
            height=40,
            font_size=15,
        ),
        Row(
            Button("问候", on_click=greet, height=38, flex_grow=1),
            Button(
                "计数 +1",
                on_click=lambda: counter.update(lambda value: value + 1),
                height=38,
                background="#0ea5e9",
                flex_grow=1,
            ),
            Button("清零计数", on_click=lambda: counter.set(0), height=38, background="#64748b"),
            gap=8,
            width="fill",
        ),
        Row(
            Button("清空输入", on_click=clear_name, height=32, background="#475569"),
            Text(counter.map(lambda value: f"Button 点击计数：{value}"), font_size=14, color="#475569"),
            gap=12,
            align="center",
        ),
        Text(greeting, font_size=15, color="#2563eb"),
        Text("Show 条件分支（双分支切换）", font_size=16, color="#0f172a"),
        Row(
            Button("切换 Show 分支", on_click=toggle_panel, height=34, background="#7c3aed"),
            Text(show_panel.map(lambda value: f"condition = {value}"), font_size=13, color="#64748b"),
            gap=10,
            align="center",
        ),
        Show(
            show_panel,
            lambda: Column(
                Text("当前渲染 when_true 分支", font_size=14, color="#15803d"),
                Text("Signal 变化时自动切换容器子树", font_size=12, color="#16a34a"),
                padding=10,
                background="#f0fdf4",
                gap=4,
                width="fill",
            ),
            lambda: Text("当前渲染 when_false 分支（再次点击切换回去）", font_size=13, color="#64748b"),
        ),
        Text("read_only TextInput", font_size=14, color="#0f172a"),
        TextInput(
            "read_only=True：可聚焦、可选中滚动，但不能编辑",
            read_only=True,
            width="fill",
            height=36,
            font_size=13,
            background="#f8fafc",
        ),
        flex_grow=0,
        flex_shrink=0,
        width=440,
        height="fill",
        padding=16,
        gap=11,
        background="#ffffff",
    )

    right_card = Column(
        Row(
            Text("For + Scroll 列表", font_size=18, color="#0f172a"),
            Text(items.map(lambda values: f"共 {len(list(values))} 项"), font_size=14, color="#2563eb"),
            justify="space-between",
            align="center",
            width="fill",
        ),
        Row(
            Button("添加一项", on_click=add_item, height=34, flex_grow=1),
            Button(
                "移除首项",
                on_click=remove_first,
                height=34,
                flex_grow=1,
                background="#ea580c",
            ),
            Button("恢复初始", on_click=reset_items, height=34, background="#64748b"),
            gap=8,
            width="fill",
        ),
        Scroll(
            Column(
                For(items, key=lambda item: item["id"], child=item_row),
                gap=8,
                padding=4,
                width="fill",
            ),
            width="fill",
            height="fill",
            padding=2,
            background="#ffffff",
        ),
        Text("右侧列表可鼠标滚轮或触控板双指滚动，支持嵌套冒泡与边缘裁剪。", font_size=12, color="#64748b"),
        width="fill",
        height="fill",
        padding=16,
        gap=12,
        background="#ffffff",
    )

    return Column(
        Row(
            Column(
                Text("pywing Native Gallery", font_size=26, color="#0f172a"),
                Text(
                    "Column · Row · Text · Button · TextInput · Scroll · Show · For · Signal",
                    font_size=13,
                    color="#64748b",
                ),
                gap=4,
            ),
            Text("ui = \"native\"", font_size=14, color="#2563eb"),
            justify="space-between",
            align="center",
            width="fill",
        ),
        Row(left_card, right_card, gap=16, width="fill", height="fill", flex_grow=1),
        width="fill",
        height="fill",
        padding=20,
        gap=16,
        background="#f1f5f9",
    )


if __name__ == "__main__":
    App(
        title="pywing native gallery",
        width=960,
        height=680,
        content=NativeView(gallery_view),
        splash=False,
    ).run()
