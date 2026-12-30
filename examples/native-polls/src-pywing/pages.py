"""Page factories for the Polls example (list, detail, results)."""

from __future__ import annotations

from typing import Any

from store import PollsStore
from widgets import card, missing_page, primary_button

from pywing import Button, Column, Element, Row, Scroll, Signal, Text
from pywing.ui import For, ProgressBar, RadioGroup, Router, Show, TextField


def list_page(store: PollsStore, router: Router) -> Column:
    admin_open = Signal(False)
    title_field = TextField("", label="投票问题", placeholder="例如：今晚吃什么？", required=True, transition=150)
    opt1 = TextField("", label="选项 1", transition=150)
    opt2 = TextField("", label="选项 2", transition=150)
    opt3 = TextField("", label="选项 3（可选）", transition=150)

    def submit_new() -> None:
        title_err = title_field.validate()
        labels = [opt1.value_signal.value.strip(), opt2.value_signal.value.strip(), opt3.value_signal.value.strip()]
        non_empty = [label for label in labels if label]
        opt1.validate(lambda _t: "至少填写两个不同选项" if len(non_empty) < 2 else None)
        opt2.validate(lambda _t: "至少填写两个不同选项" if len(non_empty) < 2 else None)
        if title_err or len(non_empty) < 2:
            return
        store.create_question(title_field.value_signal.value, non_empty)
        admin_open.set(False)
        for f in (title_field, opt1, opt2, opt3):
            f.value_signal.set("")
            f.set_error("")
        store.flash("已创建投票问题并保存到 SQLite")

    def question_row(q: dict[str, Any]) -> Column:
        qid = int(q["id"])
        return card(
            Row(
                Text(q["question_text"], font_size=17, font_weight=600, color="#1d4ed8", wrap=True),
                Text(f"{q['total_votes']} 票", font_size=13, font_weight=600, color="#2563eb"),
                gap=12,
                align="center",
                justify="space-between",
                width="fill",
                cursor="pointer",
                on_click=lambda qid=qid: router.push("detail", question_id=qid),
            ),
            Text(f"发布于 {q['pub_date']} · {q['choice_count']} 个选项", font_size=12, color="#64748b"),
            Row(
                primary_button("去投票", lambda qid=qid: router.push("detail", question_id=qid), flex_grow=1),
                primary_button("查看结果", lambda qid=qid: router.push("results", question_id=qid), color="#0ea5e9", flex_grow=1),
                Button(
                    "删除",
                    on_click=lambda qid=qid: (store.delete_question(qid), store.flash("已删除该投票问题")),
                    height=38,
                    background="#fee2e2",
                    color="#dc2626",
                    font_weight=600,
                    transition=120,
                ),
                gap=10,
                width="fill",
            ),
        )

    admin_panel = Show(
        admin_open,
        lambda: card(
            Text("Admin：新建投票问题", font_size=16, font_weight=700, color="#0f172a"),
            title_field,
            Row(opt1, opt2, opt3, gap=12, width="fill", align="start"),
            Row(
                primary_button("保存问题", submit_new),
                Button("取消", on_click=lambda: admin_open.set(False), height=38, background="#64748b"),
                gap=10,
            ),
            background="#eff6ff",
            border_color="#bfdbfe",
        ),
        None,
    )

    notice_bar = Show(
        store.notice.map(lambda s: bool(s)),
        lambda: Row(
            Text(store.notice, font_size=13, font_weight=600, color="#15803d"),
            padding=12,
            background="#dcfce7",
            radius=8,
            width="fill",
        ),
        None,
    )

    return Column(
        Row(
            Column(
                Text("Pywing Polls", font_size=26, font_weight=700, color="#0f172a"),
                Text("Django 快速上手风格投票 · 原生组件 + 可选 SQLite 插件", font_size=13, color="#64748b"),
                gap=4,
            ),
            Row(
                primary_button("＋ 新建问题", lambda: admin_open.update(lambda v: not v), color="#16a34a"),
                Button(
                    "重置示例数据",
                    on_click=lambda: (store.seed(), store.flash("已重置示例投票数据")),
                    height=38,
                    background="#ffffff",
                    color="#334155",
                    border_color="#cbd5e1",
                    border_width=1,
                ),
                gap=10,
            ),
            justify="space-between",
            align="center",
            width="fill",
        ),
        notice_bar,
        admin_panel,
        Scroll(
            Column(
                For(store.questions, key=lambda q: q["id"], child=question_row),
                Text(
                    "暂无投票问题，点击右上角「新建问题」创建。",
                    font_size=14,
                    color="#64748b",
                    visible=store.questions.map(lambda items: len(items) == 0),
                ),
                gap=12,
                width="fill",
                padding=2,
            ),
            width="fill",
            height="fill",
            flex_grow=1,
            flex_shrink=1,
            flex_basis=0.0,
            min_height=0.0,
            background="#f1f5f9",
        ),
        Text(f"SQLite 数据文件：{store.db.database_path}", font_size=11, color="#64748b", selectable=True, width="fill"),
        padding=22,
        gap=14,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


def detail_page(store: PollsStore, router: Router, params: dict[str, Any]) -> Element:
    qid = int(params.get("question_id") or 0)
    question = store.question(qid)
    if question is None:
        return missing_page(router, "该投票问题已被删除或不存在")

    choices = store.choices(qid)
    selected = Signal(None)
    vote_error = Signal("")

    def vote() -> None:
        if selected.value is None:
            vote_error.set("You didn't select a choice.（请选择一个选项后再投票）")
            return
        store.cast_vote(int(selected.value))
        store.flash("投票成功，票数已原子写入 SQLite")
        router.replace("results", question_id=qid)

    options = [{"value": int(c["id"]), "label": c["choice_text"]} for c in choices]
    radio = RadioGroup(
        selected,
        options,
        error=vote_error,
        color="#2563eb",
        font_size=15,
        gap=12,
        item_gap=10,
        transition=120,
    )

    return Column(
        Row(
            Button("← 返回列表", on_click=lambda: router.back(), height=34, background="#ffffff", color="#334155", border_color="#cbd5e1", border_width=1),
            Text("投票详情", font_size=13, color="#64748b"),
            justify="space-between",
            align="center",
            width="fill",
        ),
        card(
            Text(question["question_text"], font_size=24, font_weight=700, color="#0f172a", wrap=True, width="fill"),
            Text(f"发布于 {question['pub_date']} · 共 {len(options)} 个选项", font_size=12, color="#64748b"),
            radio,
            Row(
                primary_button("Vote 投票", vote, color="#2563eb", width=180, flex_grow=0),
                primary_button("查看当前结果", lambda: router.push("results", question_id=qid), color="#0ea5e9", width=180, flex_grow=0),
                gap=12,
                width="fill",
            ),
            Text("提示：点击整行选中，或 Tab 聚焦后按 ↑↓ 方向键切换、Space 选中；选中后自动清除未选提示。", font_size=12, color="#64748b", wrap=True, width="fill"),
            gap=16,
        ),
        padding=22,
        gap=16,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


def results_page(store: PollsStore, router: Router, params: dict[str, Any]) -> Element:
    qid = int(params.get("question_id") or 0)
    question = store.question(qid)
    if question is None:
        return missing_page(router, "该投票问题已被删除或不存在")

    choices = store.choices(qid)
    total = sum(int(c["votes"]) for c in choices)
    fill_colors = ["#2563eb", "#16a34a", "#f59e0b", "#7c3aed"]

    bars: list[Element] = [Text(f"累计 {total} 票", font_size=15, font_weight=600, color="#2563eb")]
    for idx, c in enumerate(choices):
        votes = int(c["votes"])
        ratio = (votes / total) if total > 0 else 0.0
        bars.extend(
            [
                Row(
                    Text(c["choice_text"], font_size=14, font_weight=500, color="#1e293b", wrap=True, flex_grow=1),
                    Text(f"{votes} 票（{ratio * 100:.1f}%）", font_size=13, color="#475569"),
                    justify="space-between",
                    align="center",
                    width="fill",
                ),
                ProgressBar(ratio, track_color="#e2e8f0", fill_color=fill_colors[idx % len(fill_colors)], height=12, radius=6, width="fill"),
            ]
        )

    return Column(
        Row(
            Button("← 返回列表", on_click=lambda: router.back(), height=34, background="#ffffff", color="#334155", border_color="#cbd5e1", border_width=1),
            Text("投票结果", font_size=13, color="#64748b"),
            justify="space-between",
            align="center",
            width="fill",
        ),
        card(
            Text(question["question_text"], font_size=22, font_weight=700, color="#0f172a", wrap=True, width="fill"),
            *bars,
            Row(
                primary_button("Vote again 再投一次", lambda: router.replace("detail", question_id=qid), color="#7c3aed", width=220, flex_grow=0),
                Button(
                    "给第一个选项加一票",
                    on_click=lambda: (store.cast_vote(int(choices[0]["id"])) if choices else None, router.replace("results", question_id=qid)),
                    height=38,
                    background="#f1f5f9",
                    color="#334155",
                    border_color="#cbd5e1",
                    border_width=1,
                ),
                gap=12,
                width="fill",
            ),
            gap=12,
        ),
        padding=22,
        gap=16,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )
