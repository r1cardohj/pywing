"""Real native window E2E for the examples/component-showcase exhibition app."""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path
from typing import Any

import pytest

from pywing.project import load_project
from pywing.testing import launch

ROOT = Path(__file__).resolve().parents[1]
SHOWCASE_DIR = ROOT / "examples" / "component-showcase"


def _host_exe() -> Path | None:
    if sys.platform not in ("win32", "darwin"):
        return None
    from pywing.host.launcher import host_exe_path

    exe = host_exe_path()
    return exe if exe.is_file() else None


_HOST_EXE = _host_exe()

pytestmark = pytest.mark.skipif(
    sys.platform not in ("win32", "darwin") or _HOST_EXE is None,
    reason="native pywing_host binary is available only on Windows and macOS",
)


def test_showcase_project_config_clean() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        project = load_project(SHOWCASE_DIR)
    assert [str(w.message) for w in caught] == []
    assert project.is_native_ui is True
    assert project.width == 1320 and project.height == 880


def _entries(app: Any) -> list[dict[str, Any]]:
    result = app._call("snapshot", {"full": True, "interactive": False})
    return list(result["entries"])


def _texts(app: Any) -> list[str]:
    return [
        str(e["text"])
        for e in _entries(app)
        if e.get("role") == "text" and e.get("text")
    ]


def _has_text(app: Any, value: str) -> bool:
    return value in _texts(app)


def _wait_until(predicate: Any, timeout: float = 10.0, desc: str = "") -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
        except Exception as exc:  # noqa: BLE001 - polling helper retries transient lookup
            last = repr(exc)
        if last:
            return last
        time.sleep(0.12)
    raise AssertionError(f"condition not met within {timeout}s: {desc} (last={last!r})")


def _click_exact_text(app: Any, text: str) -> None:
    entry = next(
        (e for e in _entries(app) if e.get("role") == "text" and e.get("text") == text),
        None,
    )
    assert entry is not None, f"text entry {text!r} not found in snapshot"
    app.click(entry["ref"])


def _click_switch_for_label(app: Any, label_text: str) -> None:
    entries = _entries(app)
    lbl = next(
        (e for e in entries if e.get("role") == "text" and e.get("text") == label_text),
        None,
    )
    assert lbl is not None, f"switch label {label_text!r} not in snapshot"
    ly = float(lbl["bounds"]["y"]) + float(lbl["bounds"]["height"]) / 2
    switches = [e for e in entries if e.get("role") == "switch"]
    best = min(
        switches,
        key=lambda e: abs(float(e["bounds"]["y"]) + float(e["bounds"]["height"]) / 2 - ly),
    )
    assert abs(float(best["bounds"]["y"]) + float(best["bounds"]["height"]) / 2 - ly) < 20.0
    app.click(best["ref"])


def test_component_showcase_all_pages_and_interactions(tmp_path: Path) -> None:
    session = "component-showcase-e2e"
    with launch(
        executable=_HOST_EXE,
        args=["--path", str(SHOWCASE_DIR)],
        startup_timeout=40.0,
        command_timeout=20.0,
        session=session,
        screenshots_dir=tmp_path / "shots",
    ) as app:
        # 1. Visit all 10 sections exclusively through menu Action keyboard shortcuts.
        tour = [
            ("Ctrl+1", "总览展厅 · 全组件导览"),
            ("Ctrl+2", "Action · 按钮 · 图标"),
            ("Ctrl+3", "文本输入 · TextArea · CodeEditor"),
            ("Ctrl+4", "开关 · 滑块 · 选择"),
            ("Ctrl+5", "表格 Table Model/View"),
            ("Ctrl+6", "树视图 TreeView 目录探索"),
            ("Ctrl+7", "布局实验室 Splitter · Grid · Stack"),
            ("Ctrl+8", "反馈组件 Modal · Toast · ProgressBar"),
            ("Ctrl+9", "媒体展示 RichText · Image · VirtualList"),
            ("Ctrl+0", "系统能力 Async · Timer · 多窗口 · 外观"),
        ]
        for chord, heading in tour:
            app.key(chord)
            _wait_until(lambda h=heading: h in app.snapshot(), desc=f"page {heading} via {chord}")

        # 2. Actions page: Ctrl+S triggers Action; Switch disables menu + button + shortcut together.
        app.key("Ctrl+2")
        _wait_until(lambda: "Action 触发计数：0 次（Ctrl+S / 菜单点击 / 按钮点击均计入）" in _texts(app))
        app.key("Ctrl+S")
        app.wait_for("Action 触发计数：1 次", timeout=10.0)
        _click_switch_for_label(app, "启用该 Action（菜单项同步变灰）")
        app.wait_for("· 当前已禁用", timeout=10.0)
        app.key("Ctrl+S")
        time.sleep(0.3)
        assert "Action 触发计数：1 次（Ctrl+S / 菜单点击 / 按钮点击均计入）" in _texts(app)
        _click_switch_for_label(app, "启用该 Action（菜单项同步变灰）")
        app.wait_for("· 当前启用", timeout=10.0)
        app.key("Ctrl+S")
        app.wait_for("Action 触发计数：2 次", timeout=10.0)

        # 3. Inputs page: TextInput live echo, SearchField filter, TextArea fill -> replace -> undo.
        app.key("Ctrl+3")
        _wait_until(lambda: "文本输入 · TextArea · CodeEditor" in app.snapshot())
        app.fill("TextInput 单行输入（回车提交）", "hello pywing")
        app.wait_for("实时输入：hello pywing", timeout=10.0)
        app.fill("实时过滤下方标签（试试输入 py）", "pywing")
        app.wait_for("标签过滤：命中 1/8", timeout=10.0)

        area_sel = "在这里输入多行文本"
        app.fill(area_sel, "alpha\nbeta\nbeta")
        app.wait_for("TextArea 实时统计：", text="15 字符 · 3 行", timeout=10.0)
        app.click("替换 beta→BETA")
        _wait_until(lambda: app.text(area_sel) == "alpha\nBETA\nBETA", desc="replace_all result")
        app.click("撤销 Undo")
        _wait_until(lambda: app.text(area_sel) == "alpha\nbeta\nbeta", desc="undo button reverts replace_all")

        # 4. Toggles page: Switch toggles summary text.
        app.key("Ctrl+4")
        _wait_until(lambda: "开关 · 滑块 · 选择" in _texts(app))
        _click_switch_for_label(app, "蓝牙设备连接")
        app.wait_for("实时选择汇总：", text="蓝牙=True", timeout=10.0)

        # 5. Table page: filter, row selection, inline cell edit commit, sort, clear filter.
        app.key("Ctrl+5")
        _wait_until(lambda: "Ada Lovelace" in _texts(app))
        app.fill("过滤表格姓名/角色/状态", "Grace")
        _wait_until(
            lambda: _has_text(app, "Grace Hopper") and not _has_text(app, "Ada Lovelace"),
            desc="table filter keeps Grace and hides Ada",
        )
        app.wait_for("表格状态：", text="可见 1 / 共 200", timeout=10.0)
        _click_exact_text(app, "Grace Hopper")
        app.wait_for("表格状态：", text="已选 1 行", timeout=10.0)

        app.click("编辑选中姓名")
        _wait_until(
            lambda: any(e.get("placeholder") == "Cell editor" for e in _entries(app)),
            desc="cell editor opened",
        )
        app.fill("Cell editor", "Grace Renamed")
        app.key("Enter", selector="Cell editor")
        app.wait_for("表格状态：", text="Grace Renamed", timeout=10.0)

        app.click("姓名（双击编辑）")
        _wait_until(lambda: any("排序 name" in x for x in _texts(app)), desc="sort applied")
        app.fill("过滤表格姓名/角色/状态", "")
        app.wait_for("表格状态：", text="可见 200 / 共 200", timeout=10.0)

        # 6. Tree page: collapse all / expand all / select leaf detail.
        app.key("Ctrl+6")
        _wait_until(lambda: _has_text(app, "main.py"))
        app.wait_for("TreeView 可见节点计数：", text="29 / 29", timeout=10.0)
        app.click("全部收起")
        app.wait_for("TreeView 可见节点计数：", text="4 / 29", timeout=10.0)
        _wait_until(lambda: not _has_text(app, "main.py"), desc="collapsed hides main.py")
        app.click("全部展开")
        app.wait_for("TreeView 可见节点计数：", text="29 / 29", timeout=10.0)
        _click_exact_text(app, "main.py")
        app.wait_for("当前选中：main.py", timeout=10.0)

        # 7. Layout page: Splitter save/reset/restore ratios; Grid & Stack sub-labs switch.
        app.key("Ctrl+7")
        _wait_until(lambda: "Splitter 实时比例：[0.30, 0.34, 0.36]" in _texts(app))
        app.click("保存当前比例")
        app.wait_for("Splitter 状态：", text="已保存当前比例", timeout=10.0)
        app.click("重置等分")
        app.wait_for("Splitter 实时比例：[0.34, 0.33, 0.33]", timeout=10.0)
        app.click("恢复已存比例")
        app.wait_for("Splitter 实时比例：[0.30, 0.34, 0.36]", timeout=10.0)
        app.wait_for("Splitter 状态：", text="已恢复已存比例", timeout=10.0)

        app.click("Grid 网格")
        _wait_until(lambda: _has_text(app, "Grid 单元格 6"), desc="grid lab visible")
        app.click("4 列")
        _wait_until(lambda: _has_text(app, "Grid 单元格 8"), desc="grid 4 columns mode")

        app.click("Stack 堆叠")
        _wait_until(lambda: _has_text(app, "第 1 页 · 概览页"), desc="stack lab visible")
        app.click("下一页")
        app.wait_for("Stack single 当前页码：", text="第 2 / 3 页", timeout=10.0)
        app.click("直达第 3 页")
        app.wait_for("Stack single 当前页码：", text="第 3 / 3 页", timeout=10.0)
        _wait_until(lambda: _has_text(app, "第 3 页 · 总结页"))

        # 8. Feedback page: Modal open/Escape close, nested Esc closes top only, Toast, async ProgressBar.
        app.key("Ctrl+8")
        _wait_until(lambda: "标准确认弹窗" in app.snapshot())
        app.click("标准确认弹窗")
        _wait_until(lambda: "标准确认对话框" in app.snapshot(), desc="modal A opened")
        app.key("Escape")
        _wait_until(lambda: "标准确认对话框" not in app.snapshot(), desc="modal A closed by Escape")

        app.click("嵌套双 Modal 测试")
        _wait_until(lambda: "第一层对话框" in app.snapshot())
        app.click("打开第二层 Modal")
        _wait_until(lambda: "第二层对话框" in app.snapshot())
        app.key("Escape")
        _wait_until(lambda: "第二层对话框" not in app.snapshot(), desc="Esc closes top nested modal")
        app.key("Escape")
        _wait_until(lambda: "第一层对话框" not in app.snapshot(), desc="second Esc closes layer 1 modal")

        app.click("Success 成功")
        _wait_until(lambda: "保存成功！这是一个 success 轻提示" in app.snapshot(), desc="success toast visible")

        app.click("模拟下载任务")
        app.wait_for("模拟下载：", text="已完成 100%", timeout=10.0)
        app.wait_for("当前进度：", text="当前进度：100%", timeout=10.0)

        # 9. Media page: VirtualList jump to 50,000 then back to top.
        app.key("Ctrl+9")
        _wait_until(lambda: _has_text(app, "VirtualList 虚拟行项目 1"), desc="virtual list top rows")
        app.click("跳到第 50,000 行")
        app.wait_for("VirtualList 跳转状态：", text="第 50,000 行", timeout=10.0)
        _wait_until(
            lambda: any(
                t.startswith("VirtualList 虚拟行项目 ") and 49980 <= int(t.rsplit(" ", 1)[1]) <= 50020
                for t in _texts(app)
                if t.startswith("VirtualList 虚拟行项目 ") and t.rsplit(" ", 1)[1].isdigit()
            ),
            timeout=8.0,
            desc="virtual list window materialized near row 50,000",
        )
        app.click("回到顶部")
        _wait_until(lambda: _has_text(app, "VirtualList 虚拟行项目 1"), desc="virtual list back to top")

        # 10. System page: async task, background thread Signal writes, App.post, theme switch round-trip.
        app.key("Ctrl+0")
        _wait_until(lambda: "启动 async 任务" in app.snapshot())
        app.click("启动 async 任务")
        app.wait_for("async 状态：", text="已完成 6/6", timeout=10.0)
        app.click("后台线程写 Signal")
        app.wait_for("后台线程状态：", text="已完成 10/10", timeout=10.0)
        app.click("App.post 投递任务")
        app.wait_for("App.post 状态：", text="已投递", timeout=10.0)

        _click_switch_for_label(app, "深色外观（实时切换全窗口主题）")
        app.wait_for("当前主题：Dark 深色", timeout=10.0)
        _click_switch_for_label(app, "深色外观（实时切换全窗口主题）")
        app.wait_for("当前主题：Light 浅色", timeout=10.0)

    proc = app.process
    assert proc.poll() is not None, "showcase host process did not exit cleanly after closing session"
