# Linux Preview 支持矩阵

[English](/linux-preview) | 中文

::: warning Preview 不等于通用 Linux 支持
Linux 是 pywing 验证最少的平台。Preview 仅覆盖下方明确列出的环境和后端。
无界面构建成功，不能证明 WebKitGTK 窗口能在其他发行版或显示服务器上运行。
:::

## 已声明的矩阵

| 范围 | 已声明的 Preview | 不支持或未验证 |
| --- | --- | --- |
| 发行版 / 架构 | Ubuntu 24.04 x86_64：X11 GUI 与 IPC CI；Ubuntu 26.04.1 x86_64：无界面目录产物 CI | 其他发行版和版本均未验证 |
| CPU | x86_64，使用预编译的 `pywing-launcher-x86_64` | Linux arm64 未验证，wheel 也不包含 Linux arm64 启动器 |
| UI 后端 | GTK 3.0 与 WebKit2 **4.1** GI API | 当前宿主没有 WebKit2 4.0 或 6.0 回退 |
| 显示服务器 | X11；CI 在 Ubuntu 24.04 上使用 Xvfb | 原生 Wayland 行为和各个 X11 合成器均未验证 |
| 打包 | `pyw build --bundle dir` 生成的目录产物 | 0.1 不声明 Linux installer、AppImage、Snap 或 Flatpak |
| 全局快捷键 | 仅 X11 `XGrabKey` 路径 | 纯 Wayland 会抛出 `NotSupportedError`；XWayland 只是尽力兼容，不代表原生 Wayland 支持 |

普通的 Ubuntu 单元测试任务变绿，并不等于认证了这个矩阵。GI 或显示服务
不可用的时候，GTK 测试可能跳过。

## 安装运行时依赖

Debian / Ubuntu：

```bash
sudo apt update
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
```

Fedora / RHEL：

```bash
sudo dnf install python3-gobject gtk3 webkit2gtk4.1
```

PyGObject 由系统软件包提供。如果虚拟环境中无法导入 `gi`，请让虚拟环境
能够访问系统软件包，然后重新安装项目依赖：

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e ".[dev]"
```

如果不是源码检出而是应用项目，请安装 `pywing`，不要安装 `-e ".[dev]"`。
Python 仍必须为 3.12 或更新版本。

## 诊断及其边界

运行：

```bash
pyw doctor
```

Linux WebView 检查会验证 `gi` 能否导入，以及 GTK 3.0 和 WebKit2 4.1
typelib 是否存在。缺少依赖时，请按输出中的 apt/dnf 提示修复。这些检查
**不能**证明合成器正在运行、窗口能够打开，或 X11 快捷键抓取一定成功。

在已声明的 X11 环境中，PR 工作流还会在 Xvfb 下运行
`tests/test_linux.py` 和 `scripts/smoke_linux_gui.py`。后者会打开真实的
WebKitGTK 窗口并完成一次命令往返；截图上传为 `linux-gui-smoke` artifact。

## X11、Wayland 与全局快捷键

GTK 宿主目前只能对上述 X11 场景声明验证。通过 XWayland 恰好能打开窗口，
不能据此推断支持原生 Wayland。测试其他环境时，请记录 `XDG_SESSION_TYPE`、
`DISPLAY`、`WAYLAND_DISPLAY` 和合成器。

全局快捷键插件使用 X11。纯 Wayland 会话会抛出 `NotSupportedError`；在
Wayland 上设置 `DISPLAY` 只是尝试 X11/XWayland 路径。应用仍需自行处理
快捷键冲突，并应提供应用内替代操作。

## 构建并验证目录产物

以维护中的 `examples/hello` 为例：

```bash
pyw doctor --path examples/hello
pyw build --path examples/hello --bundle dir
./examples/hello/dist/pywing-hello-fast/pywing-hello
```

最后一条命令需要在活动桌面会话中运行。目标机器仍需安装 GTK 3 和
WebKitGTK 4.1；目录产物不会包含这些系统组件。

现有 `fastbuild-smoke (ubuntu-latest)` 会构建并执行当前目录产物，然后在
迁移运行时缓存、隐藏源码目录后再次执行。
[2026-12-21 的 master 运行](https://github.com/r1cardohj/pywing/actions/runs/50735330132)
使用 Ubuntu 26.04.1 x86_64。该 fixture 是无界面的，不会创建 `App` 或
WebView，因此只验证产物执行和迁移，不验证打包 GUI。

记录新的手工结果时，请包含 commit、`/etc/os-release`、`uname -m`、
WebKitGTK 4.1 软件包版本、显示服务器/合成器、命令和产物运行 URL。任何
未实测组合都必须标为未验证，不能通过推断扩大此矩阵。
