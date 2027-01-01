"""展览馆跨展区共享状态、导航 Action、收藏 Action 与根级 Toast。"""

from __future__ import annotations

from pywing import Signal, get_window
from pywing.ui import Action, Toast
from pywing.ui.theme import Theme

PAGE_ORDER = [
    "overview",
    "actions",
    "inputs",
    "toggles",
    "table",
    "tree",
    "layout",
    "feedback",
    "media",
    "system",
]

# key: (page heading, icon, group, badge color, tagline)
SECTION_META = {
    "overview": ("总览展厅 · 全组件导览", "general", "展厅导览", "#2563eb", "展览馆全景与九大组件展区导览"),
    "actions": ("Action · 按钮 · 图标", "gear", "核心组件", "#ef4444", "Action 菜单/按钮联动、按钮画廊与图标墙"),
    "inputs": ("文本输入 · TextArea · CodeEditor", "list", "核心组件", "#0ea5e9", "单行输入、多行文本命令与等宽代码编辑器"),
    "toggles": ("开关 · 滑块 · 选择", "check", "核心组件", "#22c55e", "Switch / Checkbox / Radio / Slider / Select"),
    "table": ("表格 Table Model/View", "menu", "核心组件", "#8b5cf6", "Model/View 过滤排序、单元格编辑与虚拟滚动"),
    "tree": ("树视图 TreeView 目录探索", "drive", "核心组件", "#f59e0b", "多级目录展开收起、节点选择与详情联动"),
    "layout": ("布局实验室 Splitter · Grid · Stack", "display", "核心组件", "#06b6d4", "分栏拖拽比例、网格列权重与页面/层叠堆叠"),
    "feedback": ("反馈组件 Modal · Toast · ProgressBar", "bell", "进阶与系统", "#ec4899", "多层模态框、非阻塞轻提示与任务进度联动"),
    "media": ("媒体展示 RichText · Image · VirtualList", "image", "进阶与系统", "#14b8a6", "RichText 混排、圆角图片透明度与 10 万行列表"),
    "system": ("系统能力 Async · Timer · 多窗口 · 外观", "sun", "进阶与系统", "#f97316", "协程/后台线程投递、定时器、多窗口与材质"),
}

SIDEBAR_LABELS = {
    "overview": "总览",
    "actions": "按钮与图标",
    "inputs": "文本与编辑器",
    "toggles": "开关与选择",
    "table": "数据表格",
    "tree": "树形目录",
    "layout": "布局实验室",
    "feedback": "弹窗与反馈",
    "media": "富文本与图片",
    "system": "系统与外观",
}

SIDEBAR_ITEMS = [
    {
        "key": key,
        "label": SIDEBAR_LABELS[key],
        "icon": SECTION_META[key][1],
        "group": SECTION_META[key][2],
        "color": SECTION_META[key][3],
    }
    for key in PAGE_ORDER
]

page_key = Signal("overview")
theme_signal = Signal(Theme.light())
dark_mode = Signal(False)


def set_dark(value: bool) -> None:
    on = bool(value)
    dark_mode.set(on)
    theme_signal.set(Theme.dark() if on else Theme.light())
    try:
        get_window().set_theme("dark" if on else "light")
    except Exception:
        pass


def section_shortcut(index: int) -> str:
    return f"Ctrl+{0 if index == 9 else index + 1}"


nav_actions = [
    Action(
        label=SECTION_META[key][0],
        id=f"nav-{key}",
        shortcut=section_shortcut(i),
        on_trigger=lambda k=key: page_key.set(k),
    )
    for i, key in enumerate(PAGE_ORDER)
]

fav_enabled = Signal(True)
fav_count = Signal(0)
fav_status = Signal("提示：点击上方按钮或按 Ctrl+S（菜单「命令 → 同步收藏」）")


def _trigger_fav() -> None:
    fav_count.update(lambda n: n + 1)
    fav_status.set(f"Action 已执行，累计触发 {fav_count.value} 次")


fav_action = Action(
    "同步收藏",
    id="act-sync-fav",
    shortcut="Ctrl+S",
    on_trigger=_trigger_fav,
    enabled=fav_enabled,
)

toast_at_top = Signal(False)
toast_bottom = Toast(position="bottom", closable=True)
toast_top = Toast(position="top", closable=True)


def show_toast(message: str, kind: str = "info", duration: float = 3.0) -> None:
    target = toast_top if toast_at_top.value else toast_bottom
    target.show(message, kind=kind, duration=duration)


APP_BOX: dict[str, object] = {}
ROOT_OVERLAYS: list = []

