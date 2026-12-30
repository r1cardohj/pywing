"""macOS System Settings 风格示例：整窗 Liquid Glass 毛玻璃背景。

运行：
    pyw dev examples/liquid-glass

关键点：
1. pywing.toml 里 [app].material = "glass"（或 App(material="glass")）开启整窗原生玻璃材质，
   底层是 NSGlassEffectView（macOS 26+），旧系统自动降级为 NSVisualEffectView。
2. 根容器不要设置不透明的 background，否则会盖住玻璃。
3. 玻璃模式默认开启 fullSizeContentView 并隐藏系统标题文字，左侧栏顶部需留出
   红黄绿窗口按钮的安全间距（示例中留 48px）。
"""

from __future__ import annotations

from pywing import App, Column, NativeView, Row, Signal, Text
from pywing.ui import Checkbox, Select, Switch, TextInput
from pywing.ui.elements import Element
from pywing.window_api import get_window

selected_key = Signal("general")
search_query = Signal("")
wifi_on = Signal(True)
bluetooth_on = Signal(True)
airdrop_mode = Signal("仅限联系人")
receive_notify = Signal(True)
device_name = Signal("Jun 的 MacBook Pro")
material_choice = Signal("glass")
appearance_choice = Signal("system")

# (key, 名称, 徽标底色, 徽标字, 分组)
SIDEBAR_ITEMS = [
    ("wifi", "Wi-Fi", "#007aff", "网", "无线与网络"),
    ("bluetooth", "蓝牙", "#007aff", "牙", "无线与网络"),
    ("network", "网络", "#32ade6", "络", "无线与网络"),
    ("vpn", "VPN", "#32ade6", "V", "无线与网络"),
    ("battery", "电池", "#30d158", "电", "无线与网络"),
    ("general", "通用", "#8e8e93", "通", "系统设置"),
    ("appearance", "外观", "#1d1d1f", "颜", "系统设置"),
    ("displays", "显示器", "#007aff", "显", "系统设置"),
    ("wallpaper", "壁纸", "#32ade6", "壁", "系统设置"),
    ("sound", "声音", "#ff2d55", "声", "系统设置"),
    ("focus", "专注模式", "#5856d6", "焦", "系统设置"),
]

PAGES = {
    "wifi": ("Wi-Fi", "连接到无线网络并查看网络详情。"),
    "bluetooth": ("蓝牙", "管理附近的蓝牙设备与配对连接。"),
    "network": ("网络", "查看以太网、Wi-Fi 与防火墙状态。"),
    "vpn": ("VPN", "连接组织或私人网络。"),
    "battery": ("电池", "低电量模式与电池健康管理。"),
    "general": ("通用", "关于本机、软件更新、存储空间与隔空投送。"),
    "appearance": ("外观", "切换浅色 / 深色外观，玻璃材质会跟随系统外观变化。"),
    "displays": ("显示器", "分辨率、亮度和原彩显示。"),
    "wallpaper": ("壁纸", "桌面壁纸与屏幕保护程序。"),
    "sound": ("声音", "输出、输入与提示音设置。"),
    "focus": ("专注模式", "减少干扰，集中处理当前任务。"),
}

MATERIALS = [
    ("glass", "Liquid Glass"),
    ("glass-clear", "Clear 玻璃"),
    ("vibrancy", "Vibrancy"),
    ("none", "关闭玻璃"),
]


def badge(color: str, char: str) -> Column:
    return Column(
        Text(char, font_size=12, font_weight=700, color="#ffffff", wrap=False),
        width=22,
        height=22,
        radius=6,
        background=color,
        align="center",
        justify="center",
        flex_shrink=0,
    )


def sidebar_row(key: str, label: str, color: str, char: str) -> Row:
    active = selected_key.map(lambda current, k=key: current == k)

    def choose(k: str = key) -> bool:
        selected_key.set(k)
        return True

    text_color = active.map(lambda on: "#ffffff" if on else "#1d1d1f")
    bg = active.map(lambda on: "#007aff" if on else "#00000000")
    hover_bg = active.map(lambda on: "#007aff" if on else "#ffffff66")
    return Row(
        badge(color, char),
        Text(label, font_size=14, font_weight=500, color=text_color, wrap=False),
        width="fill",
        height=34,
        padding=(9, 0),
        gap=10,
        align="center",
        radius=8,
        background=bg,
        hover_background=hover_bg,
        cursor="pointer",
        on_click=choose,
    )


def sidebar_section(title: str, items: list[tuple]) -> Column:
    return Column(
        Text(title, font_size=11, font_weight=600, color="#4b4b50", wrap=False, margin=(10, 8, 0, 2)),
        *[sidebar_row(k, label, color, char) for k, label, color, char, _sec in items],
        width="fill",
        gap=4,
        margin=(0, 4),
    )


def pill(label: str, value: str, current: Signal[str], on_pick) -> Row:
    active = current.map(lambda v, val=value: v == val)
    return Row(
        Text(label, font_size=12, font_weight=500, color=active.map(lambda on: "#ffffff" if on else "#1d1d1f"), wrap=False),
        height=28,
        padding=(12, 0),
        align="center",
        justify="center",
        radius=14,
        background=active.map(lambda on: "#007aff" if on else "#ffffff99"),
        hover_background=active.map(lambda on: "#007aff" if on else "#ffffffcc"),
        cursor="pointer",
        on_click=lambda val=value: on_pick(val),
    )


def divider() -> Column:
    return Column(width="fill", height=1, background="#00000012")


def setting_row(label: str, control: Element, hint: str = "") -> Row:
    left = Column(
        Text(label, font_size=14, font_weight=500, color="#1d1d1f", wrap=False),
        *( [Text(hint, font_size=12, color="#6e6e73", wrap=False)] if hint else [] ),
        gap=3,
        flex_grow=1,
    )
    return Row(left, control, width="fill", align="center", justify="space-between", gap=16)


def card(*children: Element, gap: float = 12) -> Column:
    return Column(
        *children,
        width="fill",
        padding=(18, 16),
        gap=gap,
        background="#fffffff0",
        border_color="#00000014",
        border_width=1,
        radius=14,
        shadow=True,
    )


def apply_material(value: str) -> bool:
    get_window().set_material(value)
    material_choice.set(value)
    return True


def apply_appearance(value: str) -> bool:
    appearance_choice.set(value)
    get_window().set_theme(value)
    return True


def build_page() -> Element:
    q = search_query.value.strip().lower()
    groups: list[Element] = []
    for section in ("无线与网络", "系统设置"):
        items = [
            item for item in SIDEBAR_ITEMS
            if item[4] == section and (not q or q in item[1].lower())
        ]
        if items:
            groups.append(sidebar_section(section, items))

    key = selected_key.value
    title, subtitle = PAGES.get(key, PAGES["general"])

    sidebar = Column(
        TextInput(
            search_query,
            placeholder="搜索设置",
            background="#ffffffe0",
            border_color="#00000018",
            border_width=1,
            radius=8,
            height=32,
            font_size=13,
            width="fill",
        ),
        *groups,
        width=276,
        height="fill",
        padding=(12, 48, 12, 20),
        gap=4,
        flex_shrink=0,
        background="#33415512",
    )

    detail = Column(
        Text(title, font_size=26, font_weight=700, color="#111114", wrap=False),
        Text(subtitle, font_size=13, color="#3a3a3c", wrap=False),
        card(
            Text("窗口玻璃材质（点击实时切换）", font_size=12, font_weight=600, color="#6e6e73", wrap=False),
            Row(
                *[
                    pill(label, value, material_choice, apply_material)
                    for value, label in MATERIALS
                ],
                gap=8,
                align="center",
                width="fill",
            ),
            setting_row(
                "系统外观",
                Select(
                    ["system", "light", "dark"],
                    value="system",
                    on_change=lambda v: apply_appearance(str(v)),
                    width=160,
                    height=30,
                ),
                hint="macOS 26+ 使用原生 NSGlassEffectView，更低版本自动回退 NSVisualEffectView",
            ),
        ),
        card(
            setting_row("Wi-Fi", Switch(wifi_on), hint="透明玻璃不会拦截内部控件的点击和 hover"),
            divider(),
            setting_row("蓝牙", Switch(bluetooth_on)),
            divider(),
            setting_row(
                "隔空投送",
                Select(["关闭", "仅限联系人", "所有人"], value=airdrop_mode, width=160, height=30),
            ),
        ),
        card(
            Row(
                Text("设备名称", font_size=14, font_weight=500, color="#1d1d1f", flex_grow=1),
                TextInput(
                    device_name,
                    background="#ffffff99",
                    border_color="#d2d2d7",
                    radius=7,
                    height=30,
                    font_size=13,
                    width=260,
                ),
                align="center",
                width="fill",
            ),
            divider(),
            Row(
                Checkbox(receive_notify, label="接收系统通知"),
                width="fill",
            ),
        ),
        width="fill",
        height="fill",
        padding=(30, 52, 28, 28),
        gap=16,
        background="#ffffff30",
    )

    return Row(sidebar, detail, width="fill", height="fill", gap=0)


if __name__ == "__main__":
    App(
        title="Liquid Glass Settings",
        width=1040,
        height=700,
        content=NativeView(build_page),
        splash=False,
    ).run()
