"""展区 4：Switch / Checkbox / RadioGroup / Slider / Select / SegmentedControl。"""

from __future__ import annotations

from common import (
    INK,
    MUTED,
    hint,
    page_scroll,
    section_card,
    status_text,
)
from state import SECTION_META

import pywing.ui.protocol as p
from pywing import Column, Row, Signal, Text
from pywing.ui import (
    Checkbox,
    RadioGroup,
    SegmentedControl,
    Select,
    SettingRow,
    Slider,
    Switch,
)


def build_page() -> object:
    sw_wifi = Signal(True)
    sw_bt = Signal(False)
    sw_mic = Signal(True)
    cb_update = Signal(True)
    cb_notify = Signal(False)
    cb_beta = Signal(True)
    radio_mode = Signal("auto")
    radio_cup = Signal("m")
    vol_val = Signal(50.0)
    vol_text = Signal("50%")
    hue_val = Signal(0.64)
    sel_os = Signal("macOS")
    sel_drink = Signal(None)
    seg_color = Signal("blue")
    summary = Signal("")

    def refresh_summary(*_args: object) -> None:
        summary.set(
            "实时选择汇总："
            f"Wi-Fi={sw_wifi.value} · 蓝牙={sw_bt.value} · 麦克风={sw_mic.value} · "
            f"自动更新={cb_update.value} · 完成提醒={cb_notify.value} · 单选主题={radio_mode.value} · "
            f"杯型={radio_cup.value} · 亮度={vol_val.value:.0f}% · 系统={sel_os.value} · 色卡={seg_color.value}"
        )

    refresh_summary()

    sw_card = section_card(
        "Switch 开关（点击整行或按 Space 切换）",
        Switch(sw_wifi, label="Wi-Fi 无线网络", accent="#007aff", on_change=refresh_summary),
        Switch(sw_bt, label="蓝牙设备连接", accent="#22c55e", on_change=refresh_summary),
        Switch(sw_mic, label="麦克风输入增强", accent="#a855f7", on_change=refresh_summary),
        Switch(True, label="飞行模式（enabled=False 禁用态）", accent="#007aff", enabled=False),
        SettingRow(
            "SettingRow 右侧开关",
            Switch(sw_wifi, on_change=refresh_summary),
            hint="共享同一个 Wi-Fi Signal，双向同步",
            min_height=38,
            padding=(6, 0),
            label_color=INK,
            hint_color=MUTED,
        ),
        gap=10,
        width=512,
    )

    cb_card = section_card(
        "Checkbox 复选框（支持多色 accent）",
        Checkbox(cb_update, label="自动下载并安装更新", color="#007aff", on_change=refresh_summary),
        Checkbox(cb_notify, label="安装完成后发送通知", color="#22c55e", on_change=refresh_summary),
        Checkbox(cb_beta, label="包含 Beta 预览版本", color="#f59e0b", on_change=refresh_summary),
        Checkbox(True, label="禁用的复选框（enabled=False）", color="#007aff", enabled=False),
        gap=10,
        width=512,
    )

    radio_card = section_card(
        "RadioGroup 单选组（水平与垂直）",
        hint("水平方向 orientation='horizontal'："),
        RadioGroup(
            radio_mode,
            [("auto", "自动跟随系统"), ("light", "浅色模式"), ("dark", "深色模式")],
            orientation="horizontal",
            color="#2563eb",
            text_color=INK,
            font_size=12.5,
            item_gap=12,
            gap=14,
            on_change=refresh_summary,
            width="fill",
        ),
        hint("垂直方向 orientation='vertical'（含 3 元组禁用项）："),
        RadioGroup(
            radio_cup,
            [("s", "小杯 S（¥18）"), ("m", "中杯 M（¥22）"), ("l", "大杯 L（¥26）"), ("xxl", "超大杯（已售罄禁用）", False)],
            orientation="vertical",
            color="#16a34a",
            text_color=INK,
            font_size=12.5,
            item_gap=6,
            on_change=refresh_summary,
            width="fill",
        ),
        gap=8,
        width=512,
    )

    select_card = section_card(
        "Slider 滑块与 Select 下拉选择",
        Row(
            Text("亮度", font_size=12, color=MUTED, width=34, wrap=False),
            Slider(vol_val, min=0, max=100, step=5, width=250, on_change=lambda v: (vol_text.set(f"{v:.0f}%"), refresh_summary())),
            Text(vol_text, font_size=12.5, font_weight=600, color=INK, width=40, wrap=False),
            gap=8,
            align="center",
        ),
        Slider(hue_val, min=0, max=1, step=0.05, fill_color=p.color("#22c55e"), width="fill"),
        Row(
            Select(["macOS", "Windows", "Linux", "FreeBSD"], value=sel_os, on_change=lambda v: (sel_os.set(v), refresh_summary()), height=32, width=136),
            Select(
                [("apple", "Apple 苹果"), ("tea", "茉莉花茶"), ("archived", "已下架（禁用）", False), ("coffee", "拿铁咖啡")],
                value=sel_drink,
                placeholder="含禁用选项",
                on_change=refresh_summary,
                height=32,
                width=176,
            ),
            Select(["不可选 A", "不可选 B"], value="不可选 A", enabled=False, height=32, width=130),
            gap=10,
            align="center",
            width="fill",
        ),
        gap=12,
        width=512,
    )

    seg_map = {"blue": "#3b82f6", "green": "#22c55e", "purple": "#a855f7", "orange": "#f97316"}
    preview = Row(
        Column(
            Text(seg_color.map(lambda c: f"SegmentedControl 当前选中：{c}"), font_size=13, font_weight=600, color="#ffffff", wrap=False),
            padding=(10, 16),
            radius=10,
            background=seg_color.map(lambda c: seg_map.get(c, "#3b82f6")),
        ),
        hint("SegmentedControl 选中胶囊由 C++ 过渡动画平滑滑动，on_change 实时驱动上方预览色块。"),
        gap=14,
        align="center",
        width="fill",
    )

    bottom_card = section_card(
        "SegmentedControl 分段控件与全局实时汇总",
        SegmentedControl(
            seg_color,
            [("blue", "天空蓝"), ("green", "薄荷绿"), ("purple", "暮光紫"), ("orange", "暖阳橙")],
            width=460,
            height=30,
            on_change=lambda v: (seg_color.set(v), refresh_summary()),
        ),
        preview,
        status_text(summary, color=INK),
        gap=10,
    )

    return page_scroll(
        Text(SECTION_META["toggles"][0], font_size=23, font_weight=700, color=INK, wrap=False),
        hint(SECTION_META["toggles"][4]),
        Row(sw_card, cb_card, gap=16, width="fill", align="start"),
        Row(radio_card, select_card, gap=16, width="fill", align="start"),
        bottom_card,
        gap=12,
    )
