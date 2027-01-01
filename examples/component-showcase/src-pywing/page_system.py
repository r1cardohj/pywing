"""展区 10：async 协程 / 后台线程 / App.post、Timer、多窗口、主题与材质。"""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime

from common import (
    INK,
    MUTED,
    PAGE_BG,
    btn,
    hint,
    label,
    neutral_btn,
    page_scroll,
    section_card,
    status_text,
)
from state import APP_BOX, SECTION_META, dark_mode, set_dark, theme_signal

from pywing import Column, NativeView, Row, Signal, Text, get_window
from pywing.ui import ProgressBar, SegmentedControl, Switch, Timer


def _now_clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


def build_page() -> object:
    async_status = Signal("async 状态：尚未启动（点击按钮运行约 0.3s 协程）")
    async_prog = Signal(0.0)
    bg_status = Signal("后台线程状态：尚未启动（threading.Thread 直接写 Signal）")
    post_status = Signal("App.post 状态：尚未投递跨线程回调")
    busy = {"async": False}

    async def async_task() -> None:
        if busy["async"]:
            return
        busy["async"] = True
        try:
            for step in range(1, 7):
                async_prog.set(step / 6)
                async_status.set(f"async 状态：协程运行中 {step}/6（await asyncio.sleep）")
                await asyncio.sleep(0.05)
            async_status.set("async 状态：已完成 6/6（协程在共享 asyncio 循环执行，Signal 自动刷新 UI）")
        finally:
            busy["async"] = False

    def start_bg_thread() -> None:
        def worker() -> None:
            for i in range(1, 11):
                bg_status.set(f"后台线程状态：线程写入进度 {i}/10 …")
                time.sleep(0.03)
            bg_status.set("后台线程状态：已完成 10/10 次 Signal 写入（跨线程自动封送到 UI 线程）")

        threading.Thread(target=worker, daemon=True).start()

    def post_via_app() -> None:
        app = APP_BOX.get("app")
        if app is None:
            post_status.set("App.post 状态：App 实例尚未挂载")
            return
        post_status.set("App.post 状态：后台线程投递中…")

        def worker() -> None:
            time.sleep(0.08)
            app.post(lambda: post_status.set("App.post 状态：已投递！回调在原生 UI 线程执行并更新本行文本"))  # type: ignore[attr-defined]

        threading.Thread(target=worker, daemon=True).start()

    clock_text = Signal(_now_clock())
    tick_count = Signal(0)

    def on_tick() -> None:
        clock_text.set(_now_clock())
        tick_count.update(lambda n: n + 1)

    timer = Timer(1.0, on_tick, repeat=True)
    timer.start()
    timer_enabled = Signal(True)
    oneshot_status = Signal("单次定时器：尚未安排")

    def toggle_timer(on: bool) -> None:
        if on:
            timer.start()
            timer_enabled.set(True)
        else:
            timer.stop()
            timer_enabled.set(False)

    def schedule_oneshot() -> None:
        oneshot_status.set("单次定时器：已安排 1.5 秒后单次触发（Timer.single_shot）…")

        def fire() -> None:
            oneshot_status.set("单次定时器：1.5 秒单次 Timer 已触发！")

        Timer.single_shot(1.5, fire)

    async_card = section_card(
        "异步任务 · 后台线程 · App.post",
        Row(
            btn("启动 async 任务", async_task, bg="#2563eb", height=34),
            ProgressBar(async_prog, width=200, height=8),
            gap=10,
            align="center",
            width="fill",
        ),
        status_text(async_status, color=INK),
        Row(
            btn("后台线程写 Signal", start_bg_thread, bg="#7c3aed", height=32, font_size=12),
            btn("App.post 投递任务", post_via_app, bg="#0891b2", height=32, font_size=12),
            gap=10,
            align="center",
        ),
        label(bg_status),
        label(post_status),
        gap=10,
        width=512,
    )

    timer_card = section_card(
        "Timer 定时器（回调自动投递 UI 线程）",
        Text(clock_text, font_size=32, font_weight=700, font_family="Menlo", color=INK, wrap=False),
        status_text(tick_count.map(lambda n: f"Timer 滴答计数：{n} 次（1.0s 周期 repeat=True）"), color=MUTED),
        Row(
            Switch(timer_enabled, label="启用周期 Timer", accent="#22c55e", on_change=toggle_timer),
            gap=16,
            align="center",
        ),
        Row(
            neutral_btn("重置计数", lambda: tick_count.set(0), height=32, font_size=12),
            btn("安排 1.5s 单次 Timer", schedule_oneshot, height=32, font_size=12, bg="#0ea5e9"),
            gap=8,
            align="center",
        ),
        label(oneshot_status),
        gap=10,
        width=512,
    )

    child_hwnds: list[int] = []
    child_status = Signal("多窗口状态：当前已打开 0 个展览馆子窗口")

    def close_child(hwnd: int) -> None:
        try:
            get_window().close(window=hwnd, force=True)
        except Exception:
            pass
        if hwnd in child_hwnds:
            child_hwnds.remove(hwnd)
        child_status.set(f"多窗口状态：关闭了一个子窗口，剩余 {len(child_hwnds)} 个")

    def open_child() -> None:
        n = len(child_hwnds) + 1
        counter = Signal(0)
        box: dict[str, int] = {}

        def child_view() -> Column:
            return Column(
                Text(f"展览馆原生子窗口 #{n}", font_size=19, font_weight=700, color=INK, wrap=False),
                hint("每个子窗口拥有独立的 NativeView、Signal 树与原生 UI 上下文。"),
                Text(counter.map(lambda c: f"子窗口独立计数：{c}"), font_size=22, font_weight=700, color=INK, wrap=False),
                Row(
                    btn("子窗口计数 +1", lambda: counter.update(lambda v: v + 1), height=34),
                    btn("关闭本窗口", lambda: close_child(box["hwnd"]), bg="#dc2626", height=34),
                    gap=10,
                    align="center",
                ),
                padding=20,
                gap=14,
                width="fill",
                height="fill",
                background=PAGE_BG,
            )

        try:
            hwnd = int(
                get_window().open(
                    label=f"child-{int(time.time())}",
                    title=f"展览馆子窗口 #{n}",
                    width=440,
                    height=290,
                    content=NativeView(child_view, theme=theme_signal),
                )
            )
            box["hwnd"] = hwnd
            child_hwnds.append(hwnd)
            child_status.set(f"多窗口状态：当前已打开 {len(child_hwnds)} 个子窗口（最新 hwnd={hwnd}）")
        except Exception as exc:
            child_status.set(f"多窗口状态：打开失败 {exc}")

    def close_all() -> None:
        for h in list(child_hwnds):
            try:
                get_window().close(window=h, force=True)
            except Exception:
                pass
        child_hwnds.clear()
        child_status.set("多窗口状态：已关闭全部子窗口（剩余 0 个）")

    windows_card = section_card(
        "原生多窗口 window.open(NativeView)",
        Text("点击按钮打开带独立计数器与主题同步的原生子窗口；子窗口之间互不影响。", font_size=12.5, color=MUTED, wrap=True, width="fill", line_height=20),
        Row(
            btn("打开原生独立窗口", open_child, bg="#2563eb", height=36),
            neutral_btn("关闭全部子窗口", close_all, height=36),
            gap=10,
            align="center",
        ),
        status_text(child_status, color=INK),
        gap=12,
        width=512,
    )

    material_sig = Signal("none")
    mat_status = Signal("窗口材质：当前 none（标准不透明标题栏）")

    def apply_material(value: str) -> None:
        material_sig.set(value)
        try:
            get_window().set_material(value)
            mat_status.set(f"窗口材质：已切换为 {value}（原生窗口材质实时生效）")
        except Exception as exc:
            mat_status.set(f"窗口材质：当前平台切换 {value} 失败：{exc}")

    appearance_card = section_card(
        "外观主题与 Liquid Glass 材质",
        Switch(dark_mode, label="深色外观（实时切换全窗口主题）", on_change=set_dark, accent="#3b82f6"),
        hint("主题切换通过 NativeView(theme=theme_signal) 更新 C++ 控件配色，并同步驱动 themed(light, dark) 绑定与窗口外观。"),
        hint("窗口材质 SegmentedControl（macOS 26 上可体验原生 Liquid Glass）："),
        SegmentedControl(
            material_sig,
            [("none", "标准"), ("glass", "Glass"), ("glass-clear", "Clear"), ("vibrancy", "Vibrancy")],
            width=440,
            height=30,
            on_change=apply_material,
        ),
        status_text(mat_status, color=INK),
        gap=10,
        width=512,
    )

    return page_scroll(
        Text(SECTION_META["system"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["system"][4]),
        Row(async_card, timer_card, gap=16, width="fill", align="start"),
        Row(windows_card, appearance_card, gap=16, width="fill", align="start"),
        hint("提示：顶栏右侧的「深色模式」开关与这里的 Switch 共享同一个 dark_mode Signal，任意页面都可一键切换主题。"),
        gap=12,
    )
