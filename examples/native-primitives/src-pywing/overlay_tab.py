"""Overlay and form primitives showcase tab for native-primitives."""

from __future__ import annotations

from pywing import Button, Column, Row, Signal, Text
from pywing.ui import (
    Checkbox,
    Modal,
    RadioGroup,
    Select,
    Switch,
    Tabs,
    TextField,
    Toast,
)


def _caption(text: str) -> Text:
    return Text(text, font_size=12, color="#64748b", wrap=True, width="fill")


def _card(title: str, *children, subtitle: str = "") -> Column:
    items = [Text(title, font_size=16, font_weight=700, color="#0f172a")]
    if subtitle:
        items.append(
            Text(subtitle, font_size=12, color="#64748b", wrap=True, width="fill")
        )
    items.extend(children)
    return Column(
        *items,
        gap=12,
        padding=18,
        background="#ffffff",
        border_color="#e2e8f0",
        border_width=1,
        radius=10,
        width="fill",
    )


def _switch_and_tabs_card() -> Column:
    notify_on = Signal(True)
    sound_on = Signal(True)
    dark_mode = Signal(False)
    tab = Signal("overview")

    return _card(
        "Switch 开关与 Tabs 标签页（C++ 属性过渡驱动滑块动画）",
        Row(
            Switch(
                notify_on,
                label="消息通知（总开关）",
                on_change=lambda v: None,
            ),
            Switch(
                sound_on,
                label="声音提醒（受总开关联动禁用）",
                enabled=notify_on,
            ),
            Switch(
                dark_mode,
                label="深色外观开关",
                accent="#5856d6",
            ),
            gap=24,
            align="center",
            wrap=True,
        ),
        Text(
            tab.map(
                lambda v: (
                    f"Tabs 当前选中：{v} —— 下方指示条由 C++ 插值平滑滑动，切换零 Python 逐帧开销"
                )
            ),
            font_size=12,
            color="#007aff",
        ),
        Tabs(
            tab,
            [
                ("overview", "概览"),
                ("detail", "明细数据"),
                ("stats", "统计分析"),
                ("disabled", "禁用页", False),
            ],
            tab_width=132.0,
            height=40.0,
        ),
    )


def _stacked_modal_card() -> Column:
    l1_open = Signal(False)
    l2_open = Signal(False)
    layer_result = Signal("尚未测试多层叠放")

    m1 = Modal(
        l1_open,
        Text(
            "这是第一层弹窗。点击下面的按钮打开第二层，也可以试试先 Tab 移动焦点再按 Esc。",
            font_size=13,
            color="#475569",
            wrap=True,
            width="fill",
        ),
        Row(
            Button(
                "打开第二层 Modal",
                on_click=lambda: l2_open.set(True),
                background="#007aff",
                height=34,
                radius=8,
            ),
            gap=10,
            align="center",
            justify="end",
            width="fill",
        ),
        title="第一层 Modal",
        width=460,
    )
    m2 = Modal(
        l2_open,
        Text(
            "第二层叠在第一层之上（即使声明顺序在前/同 z_index，也由打开顺序决定层级）。",
            font_size=13,
            color="#475569",
            wrap=True,
            width="fill",
        ),
        Row(
            Button(
                "关闭第二层",
                on_click=lambda: (l2_open.set(False), layer_result.set("关闭了第二层")),
                background="#e9e9eb",
                color="#1c1c1e",
                height=34,
                radius=8,
            ),
            gap=10,
            align="center",
            justify="end",
            width="fill",
        ),
        title="第二层 Modal（按 Esc 只关这一层）",
        width=420,
    )

    # Mount modals at card level via a small container trick: return a Column holding them
    # and render them as overlays (overlay=True escapes normal flow).
    return _card(
        "多层叠放 Modal（浮层栈底座：打开顺序排序 + 逐级焦点还原）",
        Row(
            Button(
                "打开第一层 Modal",
                on_click=lambda: l1_open.set(True),
                background="#007aff",
                height=36,
                radius=6,
            ),
            gap=12,
        ),
        Text(layer_result, font_size=13, color="#007aff"),
        m1,
        m2,
    )


def overlay_page() -> Column:
    city_sel = Signal(None)
    os_sel = Signal("macOS")
    accent_choice = Signal("blue")
    note_text = Signal("")
    toast_top = Signal(False)

    bottom_toast = Toast(position="bottom")
    top_toast = Toast(position="top")

    def show_toast(msg: str, kind: str) -> None:
        target = top_toast if toast_top.value else bottom_toast
        target.show(msg, duration=2.4, kind=kind)

    modal_a_open = Signal(False)
    modal_b_open = Signal(False)
    modal_result = Signal("尚未操作 Modal")

    # Modal A: standard confirm dialog
    modal_a = Modal(
        modal_a_open,
        Text(
            "这是一个带焦点圈定的模态弹窗。按 Tab 焦点不会跑出弹窗，关闭后焦点自动回到打开按钮。",
            font_size=13,
            color="#475569",
            wrap=True,
            width="fill",
        ),
        Row(
            Button(
                "取消",
                on_click=lambda: modal_a.close(),
                background="#e9e9eb",
                color="#1c1c1e",
                min_width=76,
                height=34,
                radius=8,
            ),
            Button(
                "确定",
                on_click=lambda: (
                    modal_a.close(),
                    modal_result.set("标准 Modal：点击了确定"),
                ),
                background="#007aff",
                min_width=76,
                height=34,
                radius=8,
            ),
            gap=10,
            align="center",
            justify="end",
            width="fill",
        ),
        title="标准确认对话框",
        width=460,
    )

    # Modal B: nested Select / TextField / RadioGroup inside a Modal
    inner_sel_val = Signal("blue")
    inner_text = Signal("")
    inner_field = TextField(
        inner_text,
        label="备注说明",
        placeholder="弹窗内输入框（测焦点与键盘）",
        width="fill",
    )
    inner_radio = RadioGroup(
        inner_sel_val,
        [("blue", "天空蓝"), ("green", "薄荷绿"), ("purple", "暮光紫")],
        orientation="horizontal",
        gap=14,
        font_size=13,
    )
    modal_b = Modal(
        modal_b_open,
        Text(
            "下面这个 Select 浮层位于 Modal 内部，层级在遮罩之上；按 Esc 先关下拉，再按一次才关弹窗。",
            font_size=12,
            color="#64748b",
            wrap=True,
            width="fill",
        ),
        Select(
            [
                ("blue", "天空蓝 #007aff"),
                ("green", "薄荷绿 #34c759"),
                ("purple", "暮光紫 #af52de"),
            ],
            value=inner_sel_val,
            on_change=lambda v: inner_sel_val.set(v),
            width=280,
        ),
        inner_field,
        inner_radio,
        Row(
            Button(
                "取消",
                on_click=lambda: modal_b.close(),
                background="#e9e9eb",
                color="#1c1c1e",
                min_width=76,
                height=34,
                radius=8,
            ),
            Button(
                "确认并关闭",
                on_click=lambda: (
                    modal_b.close(),
                    modal_result.set(
                        f"表单 Modal：{inner_sel_val.value} / {inner_field.value_signal.value or '（无备注）'}"
                    ),
                ),
                background="#007aff",
                min_width=96,
                height=34,
                radius=8,
            ),
            gap=10,
            align="center",
            justify="end",
            width="fill",
        ),
        title="嵌套浮层表单 Modal",
        width=500,
    )

    return Column(
        _card(
            "Select — macOS NSPopUpButton 风格下拉",
            Row(
                Column(
                    Select(
                        ["北京", "上海", "广州", "深圳", "杭州"],
                        value=city_sel,
                        on_change=lambda v: city_sel.set(v),
                        placeholder="请选择城市",
                        width=210,
                    ),
                    Text(
                        city_sel.map(lambda v: f"当前值：{v or '（未选择）'}"),
                        font_size=12,
                        color="#007aff",
                    ),
                    gap=6,
                ),
                Column(
                    Select(
                        ["macOS", "Windows", "Linux"],
                        value=os_sel,
                        on_change=lambda v: os_sel.set(v),
                        width=210,
                    ),
                    Text("预选值版本（默认 macOS）", font_size=12, color="#64748b"),
                    gap=6,
                ),
                Column(
                    Select(
                        [
                            ("apple", "Apple 苹果"),
                            ("tea", "茉莉花茶"),
                            ("archived", "已下架选项（禁用）", False),
                            ("coffee", "拿铁咖啡"),
                        ],
                        value=None,
                        placeholder="含禁用选项",
                        width=220,
                    ),
                    Text("方向键自动跳过禁用项", font_size=12, color="#64748b"),
                    gap=6,
                ),
                Column(
                    Select(
                        ["不可点 A", "不可点 B"],
                        value="不可点 A",
                        enabled=False,
                        width=180,
                    ),
                    Text("enabled=False 禁用态", font_size=12, color="#64748b"),
                    gap=6,
                ),
                gap=20,
                align="start",
                wrap=True,
                width="fill",
            ),
            subtitle="浅灰圆角胶囊 + 右侧双箭头 ⇅；展开后按钮变强调蓝、白字，菜单带勾选槽与蓝底白字高亮。支持 ↑↓ 循环、Enter 选中、Esc 关闭、点击外部收起。",
        ),
        _card(
            "Modal — 模态对话框与嵌套浮层",
            Row(
                Button(
                    "打开标准确认 Modal",
                    on_click=lambda: modal_a.open(),
                    background="#007aff",
                    height=36,
                    radius=6,
                ),
                Button(
                    "打开嵌套表单 Modal",
                    on_click=lambda: modal_b.open(),
                    background="#5856d6",
                    height=36,
                    radius=6,
                ),
                gap=12,
            ),
            Text(modal_result, font_size=13, color="#007aff", wrap=True, width="fill"),
            _caption(
                "支持点遮罩关闭（可在代码里 close_on_backdrop=False 关闭）、Esc 关闭、focus_scope 焦点锁定与关闭后焦点还原。"
            ),
        ),
        _card(
            "Toast — 非阻塞轻提示（点击穿透）",
            Checkbox(
                toast_top,
                label="在窗口顶部显示 Toast（取消勾选则显示在底部）",
                font_size=13,
            ),
            Row(
                Button(
                    "Info 提示",
                    on_click=lambda: show_toast("正在同步最新数据…", "info"),
                    background="#007aff",
                    height=34,
                    radius=6,
                ),
                Button(
                    "Success 成功",
                    on_click=lambda: show_toast("保存成功，已写入本地存储", "success"),
                    background="#34c759",
                    height=34,
                    radius=6,
                ),
                Button(
                    "Warning 警告",
                    on_click=lambda: show_toast("存储空间剩余不足 10%", "warning"),
                    background="#ff9500",
                    height=34,
                    radius=6,
                ),
                Button(
                    "Error 错误",
                    on_click=lambda: show_toast("网络请求超时，请稍后重试", "error"),
                    background="#ff3b30",
                    height=34,
                    radius=6,
                ),
                gap=10,
                wrap=True,
                width="fill",
            ),
            _caption(
                "Toast 显示期间可以直接点击下面的按钮，鼠标事件会穿透非交互区域——试试连点下方 RadioGroup 或按钮验证。"
            ),
        ),
        _card(
            "配套表单组件：RadioGroup + TextField",
            Row(
                RadioGroup(
                    accent_choice,
                    [
                        ("blue", "蓝色主题"),
                        ("green", "绿色主题"),
                        ("orange", "橙色主题"),
                    ],
                    on_change=lambda v: None,
                    transition=120,
                    width=320,
                ),
                TextField(
                    note_text,
                    label="TextField 输入校验示例",
                    placeholder="输入至少 2 个字符",
                    required=True,
                    width="fill",
                ),
                gap=24,
                align="start",
                width="fill",
            ),
        ),
        _switch_and_tabs_card(),
        _stacked_modal_card(),
        bottom_toast,
        top_toast,
        modal_a,
        modal_b,
        gap=14,
        width="fill",
    )
