"""展区 3：TextInput / TextField / SearchField / TextArea / CodeEditor。"""

from __future__ import annotations

from common import (
    CARD_BORDER,
    INK,
    INPUT_BG,
    MUTED,
    SOFT_BG,
    btn,
    hint,
    label,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

from pywing import Column, Row, Signal, Text, TextInput
from pywing.ui import CodeEditor, SearchField, TextArea, TextField

TAGS = ["pywing", "Python", "原生 Native", "组件 Component", "Material", "macOS", "Window", "TextArea"]


def _ta_stats_str(t: str) -> str:
    return f"TextArea 实时统计：{len(t)} 字符 · {len(t.splitlines()) if t else 0} 行"


def _tag_summary(q: str) -> str:
    hits = [t for t in TAGS if q.strip().lower() in t.lower()]
    return f"标签过滤：命中 {len(hits)}/{len(TAGS)} · " + "、".join(hits)

CODE_SAMPLE = '''async def load_showcase(client, sections):
    """并发拉取展区元数据并渲染原生卡片。"""
    async with client.session() as session:
        tasks = [session.fetch(s.key) for s in sections]
        results = await asyncio.gather(*tasks)
    for item in results:
        render_card(item.title, theme="auto")
    return len(results)'''


def build_page() -> object:
    input_text = Signal("")
    input_echo = Signal("实时输入：尚未输入内容（在左侧输入框打字或按回车）")
    tag_status = Signal(_tag_summary(""))
    email_sig = Signal("")
    tf_error = Signal("")
    tf_status = Signal("TextField 校验：尚未验证")

    ta_text = Signal(
        "pywing TextArea 原生多行编辑体验 beta 版。\n"
        "支持撤销/重做、查找、全部替换与选区读取。\n"
        "按 Tab 可插入 4 空格缩进，Ctrl+Enter 触发提交回调。"
    )
    ta_log = Signal("最近操作：编辑器已就绪，可自由输入或点击工具栏按钮")
    ta_stats = Signal(_ta_stats_str(ta_text.value))
    ta_sel_info = Signal("选区范围：点击「读取选区」查看光标位置与选中文本")
    code_text = Signal(CODE_SAMPLE)

    def on_input_change(v: str) -> None:
        input_echo.set(f"实时输入：{v or '（空字符串）'}")

    def validate_email() -> None:
        val = email_sig.value.strip()
        if "@" not in val or "." not in val.split("@")[-1]:
            tf_error.set("请输入有效的邮箱地址（需包含 @ 与域名）")
            tf_status.set("TextField 校验失败：required=True 且格式不合法")
        else:
            tf_error.set("")
            tf_status.set(f"TextField 校验通过：{val}")

    def update_ta_change(v: str) -> None:
        ta_stats.set(_ta_stats_str(v))
        lines = len(v.splitlines()) if v else 0
        ta_log.set(f"最近操作：on_change 触发，当前 {lines} 行 / {len(v)} 字符")

    area = TextArea(
        ta_text,
        placeholder="在这里输入多行文本……试试 Ctrl+A 后输入，或点击上方工具栏按钮",
        on_change=update_ta_change,
        on_submit=lambda: ta_log.set("最近操作：Ctrl+Enter 触发 on_submit 提交回调"),
        width="fill",
        height=114,
        font_size=13,
        line_height=20,
        color=INK,
        background=INPUT_BG,
        border_color=CARD_BORDER,
        radius=8,
    )

    def _sync_stats() -> None:
        ta_stats.set(_ta_stats_str(area.text))

    def do_undo() -> None:
        ok = area.undo()
        _sync_stats()
        ta_log.set(f"最近操作：调用 area.undo() -> {'成功撤销一步' if ok else '无可撤销内容'}")

    def do_redo() -> None:
        ok = area.redo()
        _sync_stats()
        ta_log.set(f"最近操作：调用 area.redo() -> {'成功重做一步' if ok else '无可重做内容'}")

    def do_insert() -> None:
        area.insert_text("[pywing 插入片段] ")
        _sync_stats()
        ta_log.set("最近操作：area.insert_text(...) 在光标处插入文本")

    def do_replace() -> None:
        n = area.replace_all("beta", "BETA")
        _sync_stats()
        ta_log.set(f"最近操作：area.replace_all('beta', 'BETA') -> 替换 {n} 处（1 次撤销可还原）")

    def do_find() -> None:
        idx = area.find("beta")
        ta_log.set(f"最近操作：area.find('beta') -> {'未找到' if idx is None else f'选中位置索引 {idx}'}")

    def read_selection() -> None:
        start, end = area.selection()
        selected = area.selected_text()
        preview = selected if len(selected) <= 18 else selected[:18] + "…"
        ta_sel_info.set(f"选区范围：[{start}, {end}) · 选中 {end - start} 字 · 内容：{preview or '（无选区）'}")


    input_card = section_card(
        "单行输入与搜索过滤",
        TextInput(
            input_text,
            placeholder="TextInput 单行输入（回车提交）",
            on_change=on_input_change,
            on_submit=lambda: input_echo.set(f"已按回车提交：{input_text.value}"),
            height=36,
            width="fill",
            font_size=13,
            radius=8,
            color=INK,
            background=INPUT_BG,
            border_color=CARD_BORDER,
        ),
        status_text(input_echo, color=MUTED),
        SearchField(
            "",
            on_change=lambda q: tag_status.set(_tag_summary(q)),
            placeholder="实时过滤下方标签（试试输入 py）",
            height=32,
            width="fill",
        ),
        label(tag_status),
        Column(
            TextField(
                email_sig,
                label="TextField 邮箱校验（required=True）",
                placeholder="输入邮箱，如 dev@pywing.app",
                error=tf_error,
                required=True,
                height=36,
                width="fill",
            ),
            Row(btn("验证邮箱", validate_email, height=32), label(tf_status), gap=10, align="center", width="fill"),
            gap=6,
            width="fill",
        ),
        gap=8,
        width=512,
        padding=(18, 14),
    )

    stats_card = section_card(
        "TextArea 实时统计与只读预览",
        status_text(ta_stats, color=INK),
        label(ta_sel_info),
        Row(btn("读取选区", read_selection, height=32, bg="#0ea5e9"), btn("全选文本", lambda: area.select_all(), height=32, bg="#64748b"), gap=8),
        label(ta_log),
        Text("只读示例 read_only=True（可拖选复制，不可编辑）：", font_size=11.5, color=MUTED, wrap=False),
        TextArea(
            "这段文本设置了 read_only=True，适合用来展示协议、说明文档或只读日志。",
            read_only=True,
            height=56,
            width="fill",
            font_size=12,
            color=MUTED,
            background=SOFT_BG,
            border_color=CARD_BORDER,
        ),
        gap=7,
        width=512,
        padding=(18, 14),
    )

    ta_toolbar = Row(
        btn("撤销 Undo", do_undo, height=30, font_size=12),
        btn("重做 Redo", do_redo, height=30, font_size=12, bg="#4f46e5"),
        neutral_btn("全选", lambda: (area.select_all(), read_selection()), height=30, font_size=12),
        btn("插入片段", do_insert, height=30, font_size=12, bg="#0ea5e9"),
        btn("替换 beta→BETA", do_replace, height=30, font_size=12, bg="#16a34a"),
        btn("查找 beta", do_find, height=30, font_size=12, bg="#d97706"),
        gap=8,
        align="center",
        width="fill",
        wrap=True,
    )

    ta_card = section_card(
        "TextArea 多行文本编辑器",
        ta_toolbar,
        area,
        subtitle="公开方法 undo / redo / insert_text / replace_all / find / select_all 实时驱动上方统计",
        gap=8,
        padding=(18, 12),
    )

    editor_card = section_card(
        "CodeEditor 代码编辑器（Menlo 等宽预设）",
        CodeEditor(
            code_text,
            indent_width=4,
            word_wrap=False,
            height=150,
            width="fill",
            font_family="Menlo",
            font_size=12.5,
            color=INK,
            background=INPUT_BG,
            border_color=CARD_BORDER,
            radius=8,
        ),
        hint("快捷键：Tab 插入 4 空格 · Shift+Tab 减少缩进 · Ctrl+Home/End 跳首尾 · 滚轮滚动"),
        gap=8,
        padding=(18, 12),
    )

    return page_scroll(
        Text(SECTION_META["inputs"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["inputs"][4]),
        Row(input_card, stats_card, gap=16, width="fill", align="start"),
        ta_card,
        editor_card,
        gap=10,
    )
