from __future__ import annotations

import random
import threading
import time
from pathlib import Path

from overlay_tab import overlay_page

from pywing import (
    App,
    Button,
    Column,
    NativeView,
    Row,
    Scroll,
    Signal,
    Text,
    TextInput,
    get_window,
)
from pywing.ui import Checkbox, Element, Image, ProgressBar, RichText

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ICON_PATH = str(ASSETS / "updater-icon.png")
MASCOT_PATH = str(ASSETS / "mascot.png")
APP_ICON_PATH = str(ASSETS / "window-icon.png")

TABS = [
    ("rich", "富文本与排版"),
    ("image", "Image 位图"),
    ("progress", "ProgressBar 进度条"),
    ("controls", "Checkbox 与 Button"),
    ("windows", "原生多窗口"),
    ("overlay", "浮层与表单"),
]
active_tab = Signal("rich")

rich_demo_spans = [
    {"text": "RichText 支持同一段落内混排：", "size": 15, "weight": 400},
    {"text": "加粗关键字", "size": 15, "weight": 700, "color": "#0f172a"},
    {"text": "、行内等宽 ", "size": 15, "weight": 400},
    {
        "text": "pywing.invoke('run')",
        "size": 13.5,
        "weight": 400,
        "family": "Consolas",
        "color": "#be185d",
    },
    {"text": "、彩色 span 文本", "size": 15, "weight": 600, "color": "#2563eb"},
    {
        "text": "，以及跨行连续折行（不是按块硬切）：这段文字会自动按最终容器宽度换行，中英文混排与标点都参与同一文本布局。",
        "size": 15,
        "weight": 400,
    },
]
rich_copy_text = (
    "这是一段可拖选复制的只读 Text（selectable=True）。按住鼠标左键拖选这段文字，按 Ctrl+C 复制，"
    "然后点击下方的「读取剪贴板」按钮或粘贴到输入框里验证。DWrite 富文本同样支持 selectable=True 拖选复制。"
)
rich_readout = Signal("尚未读取剪贴板")


def read_clipboard() -> None:
    try:
        from pywing.host.services import HostClipboardService

        text = HostClipboardService().read_text()
        rich_readout.set(f"剪贴板内容：{text[:120]}" if text else "剪贴板当前为空或不是文本")
    except Exception as exc:  # noqa: BLE001 - demo feedback
        rich_readout.set(f"读取失败：{exc}")


def section_card(
    title: str,
    *children: Element,
    gap: float = 12,
    width: float | str = "fill",
) -> Column:
    return Column(
        Text(title, font_size=16, font_weight=700, color="#0f172a"),
        *children,
        gap=gap,
        padding=18,
        background="#ffffff",
        border_color="#e2e8f0",
        border_width=1,
        radius=10,
        width=width,
    )


def typography_page() -> Column:
    return Column(
        section_card(
            "RichText 富文本混排（DWrite range 级字重 / 字体 / 字号 / 颜色）",
            RichText(
                rich_demo_spans,
                font_size=15,
                line_height=25,
                wrap=True,
                width="fill",
                selectable=True,
            ),
            Text("上方富文本支持鼠标拖选复制", font_size=12, color="#64748b"),
        ),
        section_card(
            "font_weight 字重梯度（Segoe UI）与等宽字体",
            Text("400 Regular — 轻量原生排版 regular weight 12345", font_size=20, font_weight=400, color="#334155"),
            Text("600 SemiBold — 标题强调 标题测试 12345", font_size=20, font_weight=600, color="#1e293b"),
            Text("700 Bold — 粗体标题 标题测试 12345", font_size=20, font_weight=700, color="#0f172a"),
            Text("Consolas — monospace 等宽代码 0123456789 pip install pywing", font_size=15, font_family="Consolas", color="#0f766e"),
        ),
        section_card(
            "只读文本选择复制（Text selectable=True）",
            Text(rich_copy_text, font_size=14, wrap=True, line_height=22, color="#334155", selectable=True, width="fill"),
            Row(
                Button("读取剪贴板", on_click=read_clipboard, height=34, background="#2563eb"),
                Text(rich_readout, font_size=13, color="#0f766e", wrap=True, flex_grow=1, flex_shrink=1),
                gap=12,
                align="center",
                width="fill",
            ),
            TextInput("", placeholder="也可以在这里 Ctrl+V 粘贴验证", width="fill", height=36),
        ),
        gap=14,
        width="fill",
    )


image_source = Signal(ICON_PATH)
image_custom_path = Signal("")
image_status = Signal("当前图片来源：updater-icon.png")


def set_image_source(path: str, label: str) -> None:
    image_source.set(path)
    image_status.set(f"当前图片来源：{label}")


def load_custom_image() -> None:
    raw = image_custom_path.value.strip().strip('"')
    if not raw:
        image_status.set("请输入一个本地 PNG 或 ICO 图片路径")
        return
    p = Path(raw)
    if not p.is_file():
        image_status.set(f"文件不存在：{raw}")
        return
    image_source.set(str(p.resolve()))
    image_status.set(f"已加载自定义图片：{p.name}")


def image_page() -> Column:
    return Column(
        section_card(
            "Image（WIC 解码 PNG/ICO + D2D 圆角裁剪 + 纹理缓存）",
            Row(
                Image(image_source, width=64, height=64, radius=0, flex_shrink=0),
                Image(image_source, width=96, height=96, radius=12, flex_shrink=0),
                Image(image_source, width=128, height=128, radius=64, flex_shrink=0),
                Image(image_source, width=140, height=140, radius=20, flex_shrink=0),
                gap=28,
                align="center",
                width="fill",
            ),
            Text(
                "从左到右：radius=0 / 12（圆角矩形）/ 64（圆形裁剪）/ 20（自定义圆角），尺寸分别为 64、96、128、140px。",
                font_size=12,
                color="#64748b",
                wrap=True,
                width="fill",
            ),
            Text(image_status, font_size=13, color="#2563eb", wrap=True, width="fill"),
            Row(
                Button("蓝色下载图标", on_click=lambda: set_image_source(ICON_PATH, "updater-icon.png"), height=34, flex_grow=1),
                Button("pywing 吉祥物", on_click=lambda: set_image_source(MASCOT_PATH, "mascot.png"), height=34, background="#7c3aed", flex_grow=1),
                Button("窗口图标", on_click=lambda: set_image_source(APP_ICON_PATH, "window-icon.png"), height=34, background="#0891b2", flex_grow=1),
                gap=10,
                width="fill",
            ),
            Row(
                TextInput(image_custom_path, placeholder="输入本地 .png / .ico 文件完整路径，回车或点加载", on_submit=load_custom_image, height=36, flex_grow=1),
                Button("加载本地图片", on_click=load_custom_image, height=36, background="#475569"),
                gap=8,
                width="fill",
            ),
            width="fill",
        ),
        section_card(
            "信号驱动的图片源切换",
            Text("点击上面按钮切换 Signal 中的图片路径，Image 组件原地更新位图纹理；图片文件未变化时命中缓存不重复解码磁盘文件。", font_size=13, color="#475569", wrap=True, width="fill"),
            Image(image_source, width=96, height=96, radius=16),
            gap=10,
            width="fill",
        ),
        gap=14,
        width="fill",
    )


progress_value = Signal(0.45)
progress_detail = Signal("当前进度：45%（点击按钮触发 150ms ease-out C++ 过渡动画）")
progress_auto_running = Signal(False)
progress_animating = {"active": False}
indeterminate_demo_val = Signal(-1.0)


def adjust_progress(delta: float) -> None:
    progress_value.update(lambda v: round(max(0.0, min(1.0, v + delta)), 3))
    progress_detail.set(f"当前进度：{progress_value.value * 100:.0f}%")


def set_progress(value: float) -> None:
    progress_value.set(round(value, 3))
    progress_detail.set(f"当前进度：{progress_value.value * 100:.1f}%")


def toggle_progress_animation() -> None:
    if indeterminate_demo_val.value < 0:
        indeterminate_demo_val.set(0.65)
    else:
        indeterminate_demo_val.set(-1.0)


def simulate_download() -> None:
    if progress_animating["active"]:
        return
    progress_animating["active"] = True
    progress_auto_running.set(True)

    def worker() -> None:
        try:
            progress_value.set(0.0)
            for step in range(1, 21):
                time.sleep(0.12)
                value = round(step * 0.05, 3)
                progress_value.set(value)
                progress_detail.set(f"模拟下载中… {step * 5}%（Signal 只更新数值绑定，不重建组件树）")
        finally:
            progress_detail.set("模拟下载完成！再次点击可重新播放")
            progress_animating["active"] = False
            progress_auto_running.set(False)

    threading.Thread(target=worker, daemon=True).start()


def progress_page() -> Column:
    return Column(
        section_card(
            "确定进度（0..1 Signal）与 0.15s ease-out 平滑宽度过渡",
            ProgressBar(progress_value, track_color="#0000001a", fill_color="#007aff", height=12, radius=6, width="fill"),
            Text(progress_detail, font_size=13, color="#334155", wrap=True, width="fill"),
            Row(
                Button("-10%", on_click=lambda: adjust_progress(-0.1), height=34, background="#64748b", flex_grow=1),
                Button("+10%", on_click=lambda: adjust_progress(0.1), height=34, background="#2563eb", flex_grow=1),
                Button("50%", on_click=lambda: set_progress(0.5), height=34, background="#2563eb", flex_grow=1),
                Button("100%", on_click=lambda: set_progress(1.0), height=34, background="#16a34a", flex_grow=1),
                Button("随机值", on_click=lambda: set_progress(random.random()), height=34, background="#7c3aed", flex_grow=1),
                gap=10,
                width="fill",
            ),
            Button(
                progress_auto_running.map(
                    lambda on: "模拟下载中…（后台线程正在推进 Signal）" if on else "模拟下载进度（后台线程推进 Signal）"
                ),
                on_click=simulate_download,
                height=36,
                background="#0891b2",
            ),
        ),
        section_card(
            "不确定进度（indeterminate：C++ 原生帧动画）",
            ProgressBar(-1.0, track_color="#0000001a", fill_color="#007aff", height=8, radius=4, width="fill"),
            Text("上面这条固定为 indeterminate（值 = -1），由 C++ 引擎持续调度帧定时器自绘。", font_size=12, color="#64748b", wrap=True, width="fill"),
            ProgressBar(indeterminate_demo_val, track_color="#0000001a", fill_color="#16a34a", height=10, radius=5, width="fill"),
            Button("切换下方绿色进度条 indeterminate / 确定值 65%", on_click=toggle_progress_animation, height=36, background="#16a34a"),
            Text(
                "点击按钮让绿色进度条在 -1（C++ 帧动画自绘）和 0.65（静止确定进度）之间切换，观察 C++ 定时器只在动画时驱动帧。",
                font_size=12,
                color="#64748b",
                wrap=True,
                width="fill",
            ),
        ),
        section_card(
            "不同粗细与配色进度条",
            ProgressBar(progress_value, track_color="#e2e8f0", fill_color="#16a34a", height=6, radius=3, width="fill"),
            ProgressBar(progress_value, track_color="#1e293b", fill_color="#38bdf8", height=10, radius=5, width="fill"),
            ProgressBar(progress_value, track_color="#fef3c7", fill_color="#d97706", height=16, radius=8, width="fill"),
            gap=12,
            width="fill",
        ),
        gap=14,
        width="fill",
    )


auto_dl = Signal(True)
notify_on_finish = Signal(False)
enable_controls = Signal(True)
controls_status = Signal("勾选状态：自动下载 = True，完成提醒 = False")


def update_controls_status() -> None:
    controls_status.set(
        f"勾选状态：自动下载 = {auto_dl.value}，完成提醒 = {notify_on_finish.value}（checkbox 改变触发 on_change）"
    )


def controls_page() -> Column:
    enabled_binding = enable_controls.map(lambda v: v)
    return Column(
        section_card(
            "Checkbox（支持点击整行切换、Space 键切换、自定义主题色）",
            Checkbox(
                auto_dl,
                label="自动下载并安装未来的更新（accent #007aff）",
                on_change=lambda _v: update_controls_status(),
                color="#007aff",
                font_size=14,
            ),
            Checkbox(
                notify_on_finish,
                label="完成后提醒我（accent #16a34a）",
                on_change=lambda _v: update_controls_status(),
                color="#16a34a",
                font_size=14,
            ),
            Checkbox(
                enable_controls,
                label="启用下方「Button 状态样式」按钮组（联动 enabled）",
                on_change=lambda _v: update_controls_status(),
                color="#7c3aed",
                font_size=14,
            ),
            Checkbox(
                True,
                label="禁用状态的 Checkbox（enabled=False）",
                enabled=False,
                color="#007aff",
                font_size=14,
            ),
            Text(controls_status, font_size=13, color="#2563eb", wrap=True, width="fill"),
            Text("提示：点击某个 Checkbox 聚焦后按 Tab 移动焦点、按 Space 切换，观察键盘 focus-visible 焦点环。", font_size=12, color="#64748b", wrap=True, width="fill"),
            gap=10,
            width="fill",
        ),
        section_card(
            "Button 新属性：hover/pressed 亮度、阴影、disabled_opacity、字重、focus_outline_offset",
            Row(
                Button("标准 brightness(0.97)", height=36, background="#ffffff", color="#1d1d1f", border_color="#00000026", border_width=1, shadow=True, hover_factor=0.97, pressed_factor=0.93, disabled_opacity=0.5, focus_outline_offset=2, enabled=enabled_binding),
                Button("深色变体 hover 0.92", height=36, background="#007aff", color="#ffffff", hover_factor=0.92, pressed_factor=0.88, disabled_opacity=0.5, focus_outline_offset=2, enabled=enabled_binding),
                Button("圆角 14 + 字重 600", height=36, background="#0ea5e9", font_weight=600, radius=14, hover_factor=0.93, shadow=True, focus_outline_offset=3, enabled=enabled_binding),
                gap=10,
                width="fill",
                wrap=True,
            ),
            Row(
                Button("半透明禁用 disabled_opacity=0.5", height=36, background="#007aff", enabled=False, disabled_opacity=0.5),
                Button("传统禁用样式（对比）", height=36, background="#007aff", enabled=False),
                Button("外扩焦点环 offset=4", height=36, background="#6366f1", focus_outline_offset=4, hover_factor=0.95),
                gap=10,
                width="fill",
                wrap=True,
            ),
            Text("鼠标点击按钮不会出现焦点环（focus-visible=False）；按 Tab 切到按钮上会出现外扩蓝色焦点环（focus-visible=True）。", font_size=12, color="#64748b", wrap=True, width="fill"),
            gap=12,
            width="fill",
        ),
        gap=14,
        width="fill",
    )


child_hwnds: list[int] = []


def open_child_window(count: int = 1) -> None:
    for _ in range(count):
        counter = Signal(0)
        note = Signal("这是子窗口独立 Signal 状态，可多开互不影响。")
        prog = Signal(0.2)
        flag = Signal(True)
        hwnd_box: dict[str, int] = {}

        def view_factory(
            c: Signal[int] = counter,
            n: Signal[str] = note,
            p: Signal[float] = prog,
            fl: Signal[bool] = flag,
            box: dict[str, int] = hwnd_box,
        ) -> Element:
            return Column(
                Text("独立 NativeView 子窗口", font_size=18, font_weight=700, color="#0f172a"),
                Text(n, font_size=13, color="#475569", wrap=True, width="fill"),
                Row(
                    Button("计数 +1", on_click=lambda sig=c: sig.update(lambda v: v + 1), height=34, flex_grow=1),
                    Text(c.map(lambda v: f"子窗口计数：{v}"), font_size=14, color="#2563eb", flex_shrink=0),
                    gap=12,
                    align="center",
                    width="fill",
                ),
                ProgressBar(p, fill_color="#7c3aed", track_color="#ede9fe", height=10, radius=5, width="fill"),
                Row(
                    Button("进度 +15%", on_click=lambda sig=p: sig.update(lambda v: round((v + 0.15) % 1.0, 3)), height=32, background="#7c3aed", flex_grow=1),
                    Button("重置计数", on_click=lambda sig=c: sig.set(0), height=32, background="#64748b", flex_grow=1),
                    gap=8,
                    width="fill",
                ),
                Checkbox(fl, label="子窗口自己的 Checkbox", color="#7c3aed", font_size=13),
                Image(ICON_PATH, width=48, height=48, radius=10),
                Row(
                    Button("关闭本窗口", on_click=lambda b=box: get_window().close(window=b.get("hwnd")), height=34, background="#dc2626"),
                    Button("再开一个", on_click=lambda: open_child_window(1), height=34, background="#0ea5e9"),
                    gap=8,
                    width="fill",
                ),
                padding=18,
                gap=12,
                width="fill",
                height="fill",
                background="#ffffff",
            )

        hwnd = int(
            get_window().open(
                title=f"Native Child #{len(child_hwnds) + 1}",
                width=480,
                height=380,
                resizable=True,
                content=NativeView(view_factory),
            )
        )
        hwnd_box["hwnd"] = hwnd
        child_hwnds.append(hwnd)


def close_all_children() -> None:
    for hwnd in list(child_hwnds):
        try:
            get_window().close(window=hwnd, force=True)
        except Exception:  # noqa: BLE001
            pass
    child_hwnds.clear()


def windows_page() -> Column:
    return Column(
        section_card(
            "window.open(content=NativeView(...)) 多窗口支持",
            Text("支持从 WebView 主窗口或 NativeView 主窗口打开任意多个原生 NativeView 子窗口。每个子窗口拥有独立的 C++ PnUiContext、独立 Python Signal 树和独立自动化 driver，共享同一个 C++ 消息循环与 UI 线程。", font_size=14, color="#334155", wrap=True, line_height=22, width="fill"),
            Row(
                Button("打开 1 个子窗口", on_click=lambda: open_child_window(1), height=40, background="#2563eb", flex_grow=1),
                Button("一次打开 3 个子窗口", on_click=lambda: open_child_window(3), height=40, background="#7c3aed", flex_grow=1),
                Button("关闭全部子窗口", on_click=close_all_children, height=40, background="#dc2626", flex_grow=1),
                gap=12,
                width="fill",
            ),
            Text("试试：拖动/缩放每个子窗口，在任意子窗口里改计数或勾选 Checkbox，再关闭其中一个——其他子窗口和主窗口都不受影响。也可以用 pywing.testing.launch 自动化点击这些子窗口。", font_size=13, color="#0f766e", wrap=True, line_height=21, width="fill"),
        ),
        section_card(
            "窗口参数与样式联动",
            Text("子窗口支持 title / width / height / resizable / decorations / icon / x / y 等参数。示例中的子窗口使用 resizable=True，可拖动边框自由缩放。", font_size=13, color="#475569", wrap=True, line_height=21, width="fill"),
        ),
        gap=14,
        width="fill",
    )


PAGES = {
    "rich": typography_page,
    "image": image_page,
    "progress": progress_page,
    "controls": controls_page,
    "windows": windows_page,
    "overlay": overlay_page,
}


def main_page() -> Column:
    tab_buttons = [
        Button(
            label,
            on_click=lambda k=key: active_tab.set(k),
            height=38,
            background=active_tab.map(lambda t, k=key: "#2563eb" if t == k else "#ffffff"),
            color=active_tab.map(lambda t, k=key: "#ffffff" if t == k else "#1e293b"),
            border_color="#cbd5e1",
            border_width=1,
            radius=8,
            flex_grow=1,
            flex_shrink=1,
            hover_factor=0.95,
        )
        for key, label in TABS
    ]
    from pywing.ui import For

    return Column(
        Column(
            Text("pywing Native Primitives — 新组件与样式能力演示", font_size=24, font_weight=700, color="#0f172a"),
            Text(
                "组件：RichText · Image · ProgressBar · Checkbox · RadioGroup · TextField · Select · Modal · Toast · Router · NativeView 多窗口｜右侧「浮层与表单」页可体验 macOS 下拉/模态/轻提示",
                font_size=12,
                color="#64748b",
                wrap=True,
                width="fill",
            ),
            gap=4,
            width="fill",
        ),
        Row(*tab_buttons, gap=10, width="fill", flex_shrink=0),
        Scroll(
            For(active_tab.map(lambda t: [t]), key=lambda item: item, child=lambda key: PAGES[key]()),
            orientation="vertical",
            width="fill",
            height="fill",
            flex_grow=1,
            flex_shrink=1,
            flex_basis=0.0,
            min_height=0.0,
            background="#f1f5f9",
            padding=4,
        ),
        padding=20,
        gap=14,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


if __name__ == "__main__":
    App(
        title="pywing Native Primitives",
        width=1140,
        height=800,
        content=NativeView(main_page),
        splash=False,
    ).run()
