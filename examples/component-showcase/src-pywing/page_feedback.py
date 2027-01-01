"""展区 8：Modal（含嵌套与表单）、Toast 四色提示与 ProgressBar 联动。"""

from __future__ import annotations

import asyncio

from common import (
    BTN_NEUTRAL,
    BTN_NEUTRAL_FG,
    INK,
    MUTED,
    btn,
    hint,
    label,
    page_scroll,
    section_card,
    status_text,
)
from state import ROOT_OVERLAYS, SECTION_META, show_toast, toast_at_top

from pywing import Row, Signal, Text
from pywing.ui import Modal, ProgressBar, Select, Slider, Switch, TextField
from pywing.ui.theme import themed


def build_page() -> object:
    modal_result = Signal("Modal 结果：尚未打开弹窗（试试按 Esc 或点击遮罩关闭）")
    form_name = Signal("")
    form_city = Signal("上海")

    modal_a = Modal(
        Signal(False),
        Text("这是一个标准模态对话框：焦点被锁定在弹窗内。按 Esc、点击遮罩或点击「确定」均可关闭。", font_size=13, color=INK, wrap=True, width="fill", line_height=21),
        Row(
            btn("取消", lambda: modal_a.close(), bg=BTN_NEUTRAL, fg=BTN_NEUTRAL_FG, width=96, height=34),
            btn("确定", lambda: (modal_a.close(), modal_result.set("Modal 结果：已在标准确认对话框点击「确定」")), bg="#2563eb", width=96, height=34),
            gap=10,
            justify="end",
            width="fill",
        ),
        title="标准确认对话框",
        width=460,
        background=themed("#ffffff", "#1e293b"),
        text_color=INK,
    )

    modal_b = Modal(
        Signal(False),
        hint("弹窗内可以正常输入文本和展开 Select 下拉（下拉层级高于 Modal 遮罩；Esc 先关下拉再关弹窗）。"),
        TextField(form_name, label="昵称", placeholder="输入你的昵称（例如 Ada）", width="fill"),
        Text("所在城市（Select）：", font_size=12, color=MUTED, wrap=False),
        Select(["上海", "北京", "深圳", "杭州"], value=form_city, on_change=lambda v: form_city.set(v), width="fill"),
        Row(
            btn("取消", lambda: modal_b.close(), bg=BTN_NEUTRAL, fg=BTN_NEUTRAL_FG, width=96, height=34),
            btn(
                "保存修改",
                lambda: (
                    modal_result.set(f"表单 Modal 已提交：昵称={form_name.value or '（未填）'}，城市={form_city.value}"),
                    modal_b.close(),
                ),
                bg="#7c3aed",
                width=110,
                height=34,
            ),
            gap=10,
            justify="end",
            width="fill",
        ),
        title="表单选择对话框",
        width=500,
        background=themed("#ffffff", "#1e293b"),
        text_color=INK,
    )

    modal_l1 = Modal(
        Signal(False),
        Text("第一层弹窗已打开。点击下方按钮再打开第二层弹窗，观察浮层栈与焦点逐层还原。", font_size=13, color=INK, wrap=True, width="fill"),
        Row(
            btn("关闭第一层", lambda: modal_l1.close(), bg=BTN_NEUTRAL, fg=BTN_NEUTRAL_FG, height=34),
            btn("打开第二层 Modal", lambda: modal_l2.open(), bg="#2563eb", height=34),
            gap=10,
            justify="end",
            width="fill",
        ),
        title="第一层对话框",
        width=460,
        background=themed("#ffffff", "#1e293b"),
        text_color=INK,
    )
    modal_l2 = Modal(
        Signal(False),
        Text("这是第二层弹窗，叠在第一层遮罩与卡片之上。按一次 Esc 只关闭这一层。", font_size=13, color=INK, wrap=True, width="fill"),
        Row(
            btn("关闭第二层", lambda: (modal_l2.close(), modal_result.set("嵌套 Modal：已关闭第二层")), bg="#db2777", height=34),
            gap=10,
            justify="end",
            width="fill",
        ),
        title="第二层对话框",
        width=420,
        background=themed("#ffffff", "#1e293b"),
        text_color=INK,
    )

    ROOT_OVERLAYS.extend([modal_a, modal_b, modal_l1, modal_l2])

    modal_card = section_card(
        "Modal 模态弹窗（多层叠放 / 表单内嵌 / 焦点锁定）",
        Row(
            btn("标准确认弹窗", lambda: modal_a.open(), height=34, bg="#2563eb"),
            btn("表单与 Select 弹窗", lambda: modal_b.open(), height=34, bg="#7c3aed"),
            btn("嵌套双 Modal 测试", lambda: modal_l1.open(), height=34, bg="#db2777"),
            gap=10,
            align="center",
            width="fill",
            wrap=True,
        ),
        status_text(modal_result, color=INK),
        hint("所有 Modal 挂在根容器末尾（overlay=True 定位于窗口客户区，不挤占页面布局），支持 Esc、遮罩点击与焦点圈定。"),
    )

    toast_card = section_card(
        "Toast 非阻塞轻提示（点击穿透 · 自动消失）",
        Row(
            Switch(toast_at_top, label="在窗口顶部显示 Toast", accent="#2563eb"),
            hint("已开启 closable=True，提示右上角有 × 可手动关闭"),
            gap=20,
            align="center",
            width="fill",
        ),
        Row(
            btn("Info 提示", lambda: show_toast("正在同步展览馆配置…（info 提示）", "info"), bg="#2563eb"),
            btn("Success 成功", lambda: show_toast("保存成功！这是一个 success 轻提示", "success", duration=4.0), bg="#16a34a"),
            btn("Warning 警告", lambda: show_toast("存储空间剩余不足 10%（warning 警告）", "warning", duration=4.0), bg="#d97706"),
            btn("Error 错误", lambda: show_toast("网络请求超时，请稍后重试（error 错误）", "error", duration=4.0), bg="#dc2626"),
            gap=10,
            align="center",
            width="fill",
            wrap=True,
        ),
    )

    prog = Signal(0.42)
    prog_text = Signal("当前进度：42%")
    dl_status = Signal("模拟下载：空闲（点击按钮体验 async 协程每 100ms 推进进度）")
    running = {"busy": False}

    async def download_task() -> None:
        if running["busy"]:
            return
        running["busy"] = True
        try:
            prog.set(0.0)
            prog_text.set("当前进度：0%")
            for step in range(1, 11):
                prog.set(step / 10)
                prog_text.set(f"当前进度：{step * 10}%")
                dl_status.set(f"模拟下载：进行中 {step * 10}%（async 协程推进 Signal）")
                await asyncio.sleep(0.1)
            dl_status.set("模拟下载：已完成 100%！已触发成功 Toast")
            show_toast("模拟下载任务 100% 完成（async + ProgressBar + Toast 联动）", kind="success", duration=3.5)
        finally:
            running["busy"] = False

    progress_card = section_card(
        "ProgressBar 进度条（确定值与 C++ 原生 indeterminate 动画）",
        Row(
            Slider(prog, min=0.0, max=1.0, width=340, on_change=lambda v: (prog.set(v), prog_text.set(f"当前进度：{v * 100:.0f}%"))),
            label(prog_text),
            btn("模拟下载任务", download_task, bg="#0891b2", height=32),
            gap=14,
            align="center",
            width="fill",
        ),
        ProgressBar(prog, height=12, radius=6, fill_color="#2563eb", track_color=themed("#dbeafe", "#1e3a8a")),
        hint("上方标准 12pt 进度条与滑块共享同一个 Signal；下面两条演示细/粗变体："),
        ProgressBar(prog, height=5, radius=2.5, fill_color="#16a34a", track_color=themed("#dcfce7", "#14532d")),
        ProgressBar(prog, height=18, radius=9, fill_color="#d97706", track_color=themed("#fef3c7", "#451a03")),
        hint("Indeterminate（value=-1.0，由 C++ 定时器帧动画驱动，不消耗 Python 逐帧开销）："),
        ProgressBar(-1.0, height=8, radius=4, fill_color="#7c3aed"),
        ProgressBar(-1.0, height=12, radius=6, fill_color="#0891b2"),
        status_text(dl_status, color=INK),
        gap=9,
    )

    return page_scroll(
        Text(SECTION_META["feedback"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["feedback"][4]),
        modal_card,
        toast_card,
        progress_card,
        gap=12,
    )
