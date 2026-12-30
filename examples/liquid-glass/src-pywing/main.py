"""macOS System Settings 1:1 风格示例：整窗 Liquid Glass + 官方设置组件。

运行：
    pyw dev examples/liquid-glass

参数对照本机 macOS System Settings 实测（逻辑点 pt）：
- 窗口宽 740，侧栏宽 232，选中蓝 #2f6eed，选中行高 32，圆角 8
- 侧栏图标块 20x20 距行左 9pt、距文字 8pt，搜索框高 28
- 右侧主内容水平内边距 20、卡片底色 #f7f7f7、圆角 12、行高 48、分隔线 #ebebeb 缩进对齐文字
"""

from __future__ import annotations

import pywing.ui.protocol as p
from pywing import App, Column, NativeView, Row, Signal, Text
from pywing.ui import (
    Card,
    Divider,
    SegmentedControl,
    Select,
    SettingRow,
    Sidebar,
    Switch,
    TextInput,
)
from pywing.ui.elements import Element, Icon
from pywing.ui.protocol import Insets
from pywing.ui.theme import Theme
from pywing.window_api import get_window

selected_key = Signal("general")
wifi_on = Signal(True)
bluetooth_on = Signal(True)
airdrop_mode = Signal("Contacts Only")
notify_on = Signal(True)
device_name = Signal("MacBook Pro")
material_choice = Signal("glass")
accent_color = Signal("#2f6eed")

SIDEBAR_ITEMS = [
    {"key": "wifi", "label": "Wi-Fi", "icon": "wifi", "color": "#2f86f6"},
    {"key": "bluetooth", "label": "Bluetooth", "icon": "bluetooth", "color": "#2f86f6"},
    {"key": "network", "label": "Network", "icon": "globe", "color": "#2f86f6"},
    {"key": "vpn", "label": "VPN", "icon": "lock", "color": "#2f86f6"},
    {"key": "battery", "label": "Battery", "icon": "battery", "color": "#2fc65c"},
    {"key": "general", "label": "General", "icon": "gear", "color": "#8e8e93"},
    {"key": "accessibility", "label": "Accessibility", "icon": "accessibility", "color": "#2f86f6"},
    {"key": "appearance", "label": "Appearance", "icon": "sun", "color": "#1d1d1f"},
    {"key": "displays", "label": "Displays", "icon": "display", "color": "#2f86f6"},
    {"key": "wallpaper", "label": "Wallpaper", "icon": "wallpaper", "color": "#32ade6"},
    {"key": "sound", "label": "Sound", "icon": "sound", "color": "#ff3b30"},
    {"key": "notifications", "label": "Notifications", "icon": "bell", "color": "#ff3b30"},
    {"key": "focus", "label": "Focus", "icon": "moon", "color": "#5e5ce6"},
]

PAGES = {
    "wifi": ("Wi-Fi", "Connect to wireless networks and view network details."),
    "bluetooth": ("Bluetooth", "Manage nearby Bluetooth devices and pairings."),
    "network": ("Network", "View Ethernet, Wi-Fi, firewall and VPN status."),
    "vpn": ("VPN", "Connect to an organization or private network."),
    "battery": ("Battery", "Low power mode, battery health and charging options."),
    "general": ("General", "Manage your overall setup and preferences for Mac, such as software updates, device language, AirDrop, and more."),
    "accessibility": ("Accessibility", "Vision, hearing, motor and cognitive accessibility features."),
    "appearance": ("Appearance", "Switch light or dark appearance; glass and controls follow."),
    "displays": ("Displays", "Resolution, brightness, True Tone and Night Shift."),
    "wallpaper": ("Wallpaper", "Desktop pictures and screen savers."),
    "sound": ("Sound", "Sound effects, output volume and input devices."),
    "notifications": ("Notifications", "Alerts, banners and Do Not Disturb delivery."),
    "focus": ("Focus", "Reduce distractions and stay focused on the task at hand."),
}

MATERIAL_SEGMENTS = [
    ("glass", "Glass"),
    ("glass-clear", "Clear"),
    ("vibrancy", "Vibrancy"),
    ("none", "Off"),
]


def native_switch(sig: Signal[bool], on_change=None) -> Element:
    return Switch(
        sig,
        on_change=on_change,
        accent="#2f6eed",
        track_width=38.0,
        track_height=22.0,
        inset=2.0,
    )



def profile_header() -> Column:
    avatar = Column(
        Icon("person", size=22.0, color="#ffffff", flex_shrink=0),
        width=38.0,
        height=38.0,
        radius=19.0,
        background="#9b9ba0",
        align="center",
        justify="center",
        flex_shrink=0,
    )
    name_block = Column(
        Text("Jun Hou", font_size=13.0, font_weight=600, color="#1d1d1f", wrap=False),
        Text("Apple Account", font_size=11.0, color="#6e6e73", wrap=False),
        gap=2.0,
        justify="center",
    )
    return Column(
        Row(avatar, name_block, gap=10.0, align="center", padding=(8, 0), width="fill"),
        Column(
            Row(
                Text("Update Apple Account", font_size=11.0, font_weight=500, color="#1d1d1f", wrap=False, flex_grow=1),
                Column(
                    Text("1", font_size=10.0, font_weight=600, color="#ffffff", wrap=False),
                    width=16.0,
                    height=16.0,
                    radius=8.0,
                    background="#ff3b30",
                    align="center",
                    justify="center",
                ),
                align="center",
                width="fill",
            ),
            width="fill",
            padding=(10, 4),
            background="#ffffff55",
            radius=7.0,
        ),
        width="fill",
        gap=12.0,
        margin=(0, 12, 0, 26),
    )


def apply_material(value: str) -> bool:
    get_window().set_material(value)
    material_choice.set(value)
    return True


def apply_appearance(value: str) -> bool:
    controller = get_window()
    controller.set_theme(value)
    ctx = getattr(controller, "_context", None)
    if ctx is not None and hasattr(ctx, "set_theme"):
        ctx.set_theme(Theme.dark() if value == "dark" else Theme.light())
    return True


def apply_accent(value: str) -> bool:
    accent_color.set(value)
    return True


def build_page() -> Element:
    title = PAGES.get(selected_key.value, PAGES["general"])[0]
    subtitle = PAGES.get(selected_key.value, PAGES["general"])[1]

    sidebar = Sidebar(
        SIDEBAR_ITEMS,
        value=selected_key,
        searchable=True,
        search_placeholder="Search",
        header=profile_header(),
        width=232.0,
        accent=accent_color.value,
        font_size=13.0,
        item_height=32.0,
        badge_size=20.0,
        top_padding=56.0,
        background="#ececee59",
        on_change=lambda key: selected_key.set(key),
    )
    # Search inset aligned to native 14pt leading inset (sidebar pad is 10pt).
    sidebar.search._property(p.PROP_MARGIN, Insets(4.0, 6.0, 4.0, 6.0))

    back_forward = Row(
        Icon("chevron-left", size=13.0, color="#3a3a3c", flex_shrink=0),
        Column(width=1.0, height=14.0, background="#00000018", flex_shrink=0),
        Icon("chevron-right", size=13.0, color="#8e8e93", flex_shrink=0),
        width=64.0,
        height=28.0,
        radius=14.0,
        background="#ffffff99",
        border_color="#00000012",
        border_width=1.0,
        align="center",
        justify="space-around",
        flex_shrink=0,
    )
    toolbar = Row(
        back_forward,
        Text(title, font_size=15.0, font_weight=600, color="#1d1d1f", wrap=False),
        gap=14.0,
        align="center",
        width="fill",
        height=34.0,
    )

    hero_icon = Column(
        Icon("gear", size=30.0, color="#ffffff", flex_shrink=0),
        width=48.0,
        height=48.0,
        radius=11.0,
        background="#8e8e93",
        align="center",
        justify="center",
    )
    hero = Card(
        Column(
            hero_icon,
            Text(title, font_size=20.0, font_weight=700, line_height=26.0, color="#1d1d1f", wrap=False, margin=(0, 14, 0, 10)),
            Text(subtitle, font_size=12.0, line_height=17.0, color="#6e6e73", wrap=True, align="center", width="fill"),
            gap=0.0,
            align="center",
            width="fill",
        ),
        background="#f7f7f7",
        radius=12.0,
        padding=Insets(24.0, 22.0, 24.0, 20.0),
        width="fill",
    )

    about_group = Card(
        SettingRow("About", icon="display", icon_color="#8e8e93", trailing=Text("MacBook Pro", font_size=12.0, color="#6e6e73", wrap=False), chevron=True, min_height=48.0, padding=(10, 12), gap=14.0),
        Divider(inset=46.0, end_inset=12.0),
        SettingRow("Software Update", icon="gear", icon_color="#8e8e93", trailing=Text("macOS 27.3", font_size=12.0, color="#6e6e73", wrap=False), chevron=True, min_height=48.0, padding=(10, 12), gap=14.0),
        Divider(inset=46.0, end_inset=12.0),
        SettingRow("Storage", icon="drive", icon_color="#8e8e93", trailing=Text("512 GB", font_size=12.0, color="#6e6e73", wrap=False), chevron=True, min_height=48.0, padding=(10, 12), gap=14.0),
        background="#f7f7f7",
        radius=12.0,
        padding=0.0,
        width="fill",
    )

    controls_group = Card(
        SettingRow("Glass material", SegmentedControl(material_choice, MATERIAL_SEGMENTS, on_change=apply_material, height=28.0, font_size=11.5, gap=2.0, padding=2.0), icon="display", icon_color="#3a82f6", min_height=48.0, padding=(10, 10), gap=14.0),
        Divider(inset=46.0, end_inset=12.0),
        SettingRow("Wi-Fi", native_switch(wifi_on), icon="wifi", icon_color="#2f86f6", min_height=46.0, padding=(10, 10), gap=14.0),
        Divider(inset=46.0, end_inset=12.0),
        SettingRow("Appearance", Select(["light", "dark", "system"], value="system", on_change=lambda v: apply_appearance(str(v)), height=28.0, font_size=12.0, width=128.0), icon="sun", icon_color="#1d1d1f", min_height=46.0, padding=(10, 10), gap=14.0),
        Divider(inset=46.0, end_inset=12.0),
        SettingRow("Device name", TextInput(device_name, background="#ffffffcc", border_color="#00000018", radius=6.0, height=28.0, font_size=12.0, width=168.0), icon="info", icon_color="#8e8e93", min_height=46.0, padding=(10, 10), gap=14.0),
        background="#f7f7f7",
        radius=12.0,
        padding=0.0,
        width="fill",
    )

    hero._property(p.PROP_MARGIN, Insets(0.0, 12.0, 0.0, 0.0))
    toolbar._property(p.PROP_MARGIN, Insets(0.0, 6.0, 0.0, 0.0))
    detail = Column(
        toolbar,
        hero,
        about_group,
        controls_group,
        width="fill",
        height="fill",
        padding=Insets(20.0, 0.0, 20.0, 20.0),
        gap=10.0,
        background="#ffffffb8",
    )
    root = Row(sidebar, detail, width="fill", height="fill", gap=0.0)
    root.sidebar_ref = sidebar
    return root


if __name__ == "__main__":
    App(
        title="General",
        width=740,
        height=680,
        content=NativeView(build_page),
        splash=False,
    ).run()
