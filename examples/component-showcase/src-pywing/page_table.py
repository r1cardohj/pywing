"""展区 5：Table / TableColumn / TableModel 过滤、排序、编辑与虚拟滚动。"""

from __future__ import annotations

from common import (
    INK,
    btn,
    hint,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

import pywing.ui.protocol as p
from pywing import Row, Signal, Text
from pywing.ui import SearchField, Table, TableColumn, TableModel
from pywing.ui.signal import combine
from pywing.ui.theme import current_theme, is_dark_theme

FIRST_NAMES = [
    "Ada Lovelace", "Grace Hopper", "Alan Turing", "Guido van Rossum",
    "Linus Torvalds", "Barbara Liskov", "Ken Thompson", "Edsger Dijkstra",
    "Margaret Hamilton", "Donald Knuth", "Katherine Johnson", "Dennis Ritchie",
]
ROLES = ["架构师", "研发工程师", "设计师", "测试工程师", "产品经理"]
STATUSES = ["在线", "专注中", "离线"]


def make_rows(count: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for i in range(1, count + 1):
        name = FIRST_NAMES[i - 1] if i <= len(FIRST_NAMES) else f"Developer {i}"
        rows.append(
            {
                "id": i,
                "name": name,
                "role": ROLES[(i - 1) % len(ROLES)],
                "score": 55 + (i * 37) % 46,
                "status": STATUSES[(i - 1) % len(STATUSES)],
            }
        )
    return rows


def parse_score(text: str) -> int:
    value = int(text.strip())
    if not 0 <= value <= 100:
        raise ValueError("score out of range")
    return value


def build_page() -> object:
    search_sig = Signal("")
    status_sig = Signal("表格状态：就绪")

    model = TableModel(make_rows(200), key="id", search_fields=["name", "role", "status"])
    columns = [
        TableColumn("id", label="ID", width=0.55, min_width=52, align="center", editable=False),
        TableColumn("name", label="姓名（双击编辑）", width=2.5, min_width=150, editable=True),
        TableColumn("role", label="角色", width=1.5, min_width=110, editable=False),
        TableColumn(
            "score",
            label="分数（可编辑 0-100）",
            width=1.3,
            min_width=110,
            align="end",
            editable=True,
            formatter=lambda v: f"{v}",
            parser=parse_score,
        ),
        TableColumn("status", label="状态", width=1.0, min_width=80, align="center", editable=False),
    ]

    def refresh_status(extra: str = "") -> None:
        sel = len(table.selected_keys.value)
        mode_note = "5000 行模式" if model.total_count > 200 else "200 行模式"
        status_sig.set(
            f"表格状态：可见 {table.visible_count} / 共 {model.total_count} 行（{mode_note}） · "
            f"已选 {sel} 行 · 过滤「{search_sig.value or '无'}」 · "
            f"排序 {model.sort_key or '默认'}{(' ↑' if model.sort_ascending else ' ↓') if model.sort_key else ''}"
            + (f" · {extra}" if extra else "")
        )

    def on_select(keys: list[object]) -> None:
        names = [str(r["name"]) for r in table.selected_rows[:3]]
        refresh_status(f"选中：{'、'.join(names) if names else '无'}")

    def on_edit_cell(row_key: object, col_key: str, value: object) -> bool:
        ok = model.update_cell(row_key, col_key, value)
        refresh_status(f"上次编辑：ID {row_key} 的 {col_key} → {value}（{'成功' if ok else '失败'}）")
        return ok

    table = Table(
        model,
        columns,
        row_height=32,
        header_height=36,
        height=356,
        width="fill",
        on_select=on_select,
        on_edit=on_edit_cell,
        zebra=True,
    )
    model.subscribe(refresh_status)

    orig_row_child = table.list.child

    def themed_row_child(item):
        row = orig_row_child(item)
        bg = combine(
            table.selected_keys,
            current_theme,
            lambda keys, theme, pos=item.position, k=item.row_key: (
                ("#1e3a8a" if is_dark_theme(theme) else "#dbeafe")
                if k in keys
                else (("#162032" if pos % 2 else "#0f172a") if is_dark_theme(theme) else ("#f8fafc" if pos % 2 else "#ffffff"))
            ),
        )
        row._property(p.PROP_BACKGROUND, bg)
        return row

    table.list.child = themed_row_child

    def apply_search(q: str) -> None:
        search_sig.set(q)
        table.set_filter(q)
        refresh_status()

    def add_row() -> None:
        rows = model.rows
        new_id = max((int(r["id"]) for r in rows), default=0) + 1
        rows.append({"id": new_id, "name": f"New Member {new_id}", "role": "研发工程师", "score": 88, "status": "在线"})
        search_sig.set("")
        table.set_filter("")
        model.set_rows(rows)
        table.select_key(new_id)
        refresh_status(f"已新增 ID={new_id} 行并选中")

    def delete_selected() -> None:
        keys = set(table.selected_keys.value)
        if not keys:
            refresh_status("删除失败：请先点击选择至少一行")
            return
        model.set_rows([r for r in model.rows if r["id"] not in keys])
        table.selected_keys.set([])
        refresh_status(f"已删除 {len(keys)} 行选中记录")

    def edit_first_selected() -> None:
        keys = table.selected_keys.value
        target = keys[0] if keys else model.visible_items()[0][0]
        ok = table.start_edit(target, "name")
        refresh_status(f"已打开 ID={target} 姓名单元格编辑器（按 Enter 提交 / Esc 取消）：{ok}")

    def reset_sort() -> None:
        table.set_sort(None)
        refresh_status("已重置排序")

    refresh_status()

    toolbar1 = Row(
        SearchField(search_sig, placeholder="过滤表格姓名/角色/状态", on_change=apply_search, height=32, width=250),
        btn("新增一行", add_row, height=32, font_size=12, bg="#16a34a"),
        btn("删除选中行", delete_selected, height=32, font_size=12, bg="#dc2626"),
        neutral_btn("编辑选中姓名", edit_first_selected, height=32, font_size=12),
        gap=8,
        align="center",
        width="fill",
        wrap=True,
    )
    toolbar2 = Row(
        btn("切回 200 行", lambda: (model.set_rows(make_rows(200)), refresh_status("已加载 200 行")), height=30, font_size=12, bg="#8b5cf6"),
        btn("加载 5000 行", lambda: (model.set_rows(make_rows(5000)), refresh_status("已加载 5000 行虚拟数据")), height=30, font_size=12, bg="#7c3aed"),
        neutral_btn("重置排序", reset_sort, height=30, font_size=12),
        neutral_btn("取消选择", lambda: (table.selected_keys.set([]), refresh_status()), height=30, font_size=12),
        hint("提示：单击表头切换升序/降序/不排序三态；拖动表头分隔线调整列宽"),
        gap=8,
        align="center",
        width="fill",
        wrap=True,
    )

    return page_scroll(
        Text(SECTION_META["table"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["table"][4]),
        section_card(
            "Table 数据表格实战",
            toolbar1,
            toolbar2,
            table,
            status_text(status_sig, color=INK),
            hint("列属性：TableColumn(width=相对权重, min_width=最小像素, sortable, editable, align='end', parser=int 校验, formatter)。双击「姓名」或「分数」单元格直接编辑；分数输入非数字或超出 0-100 会拒绝提交。"),
            gap=10,
            padding=(14, 18),
        ),
        gap=12,
    )
