# 打包与故障排查指南

[English](/packaging) | 中文

本指南以维护中的 [`examples/hello`](https://github.com/r1cardohj/pywing/tree/master/examples/hello)
为例，覆盖开发、测试、打包、安装和诊断。不需要阅读框架源码，也不需要
再创建示例应用。

## 支持等级与机器角色

0.1 的目标是 Windows 生产试用就绪、macOS beta 和 Linux Preview。发布级
门槛见 [RC 状态](/zh/beta)，Linux 的限定范围见
[Linux Preview 矩阵](/zh/linux-preview)。macOS 公证和干净机器签名验证仍是
独立发布门槛；未签名的本地构建不能称为已公证发布版本。

| 角色 | 必需工具 |
| --- | --- |
| 构建机器 | Python 3.12+、pip 或 uv、Git、Node.js/npm，以及下方平台依赖 |
| Windows 目标机 | 带桌面会话的 Windows 和 WebView2 Evergreen；不需要 Python、Node.js、编译器或 Inno Setup |
| macOS 目标机 | 兼容的 macOS 用户会话；打包应用不需要 Python 或 Node.js |
| Linux 目标机 | 在已声明的活动桌面会话中安装 GTK 3 和 WebKitGTK 4.1 |

默认 Windows 构建使用预编译启动器，不需要 MSVC。只有生成 Windows
installer 时才需要 Inno Setup 6。Linux 产物不包含 GTK 或 WebKitGTK。

## 1. 获取并检查维护中的示例

```bash
git clone https://github.com/r1cardohj/pywing.git
cd pywing
uv sync --group dev
npm --prefix examples/hello ci
uv run pyw doctor --path examples/hello
```

uv 不是必需的。没有 uv 时，请创建 Python 3.12+ 虚拟环境，执行
`python -m pip install -e ".[dev]"`，然后直接运行 `pyw`。Linux 还需按
[Linux Preview 指南](/zh/linux-preview) 让虚拟环境能够访问系统 GI 绑定。

`pyw doctor` 是只读检查。必需项失败时会返回非零状态；请阅读 `fix` 提示，
不要忽略失败继续发布。

## 2. 打包前先开发和测试

启动 Vite 和 Python 后端：

```bash
uv run pyw dev --path examples/hello
```

默认开发模式会在后端修改后重启 Python，前端使用 Vite HMR。如果配置的
strict port 已被占用，请先停止其他开发服务器。

运行示例的前端测试：

```bash
npm --prefix examples/hello test
```

自己的应用应使用 `pywing.testing.MockRuntime` 测试 Python 命令，使用
`@pywing/api/mocks` 测试前端交互。打包成功不能代替这些测试。

## 3. 构建目录产物

从仓库根目录运行：

```bash
uv run pyw build --path examples/hello --bundle dir
```

构建会执行 `npm run build`、收集 Python 依赖、准备独立 CPython 运行时，
并生成目录产物。默认输出为：

```text
examples/hello/dist/pywing-hello-fast/
```

诊断 Windows 或 macOS 应用时，可使用 `--console` 保留控制台。只有在
`dist-frontend` 已经最新时才能使用 `--skip-frontend`；它不会修复缺失或
过期的前端。

### 各平台产物格式

| 平台 | 命令 | 输出 |
| --- | --- | --- |
| Windows | `pyw build --bundle zip` | `dist/<AppName>.zip` |
| Windows | `pyw build --bundle installer` | `dist/<AppName>-setup.exe` |
| macOS | `pyw build --bundle app` | 目录产物中的 `.app` |
| macOS | `pyw build --bundle dmg` | 磁盘映像 |
| macOS / Windows | `pyw build --bundle zip` | ZIP 产物 |
| Linux | `pyw build --bundle dir` | 可迁移目录产物，但受 Preview 矩阵约束 |

本地未签名 macOS 构建可添加 `--no-sign`。不能用它暗示 Gatekeeper/公证
验证已经完成。Windows 产物目前未签名；安装、升级和签名检查见
[Windows 发布清单](/zh/windows-release)。

## 4. 安装或迁移产物

### Windows

在源码树之外解压 ZIP，或运行 installer。目标机缺少 WebView2 时安装
Evergreen Runtime。干净 VM、升级和卸载步骤见
[Windows 发布清单](/zh/windows-release)。

### macOS

把 `.app` 移到另一个目录并启动，确认它不依赖源码检出。干净机器上的
公证发布需要签名凭据和独立的 macOS 发布验证。在此之前，应把产物记录为
未签名或 ad-hoc 签名，支持等级保持 beta。

### Linux

安装 GTK 3 / WebKitGTK 4.1 系统依赖，然后运行：

```bash
./examples/hello/dist/pywing-hello-fast/pywing-hello
```

只声明 [Linux Preview 矩阵](/zh/linux-preview) 中的组合。无界面产物执行
检查不能证明打包 GUI 已验证。

任何平台都不要把用户数据放在安装目录中；升级和卸载可能替换或删除该目录。

## 5. 配置应用资源

稳定的 `[app]` 和 `[build]` 配置键见
[配置稳定性契约](/zh/api-stability)。最小应用示例：

```toml
[app]
name = "my-app"
entry = "src-pywing/main.py"
title = "My App"
url = "pywing://localhost/"

[build]
output = "dist"
frontend_dir = "src"
frontend_dist = "dist-frontend"
before_build_command = "npm run build"
bundle = "dir"
```

使用 `extra_resources` 添加非 Python 文件：

```toml
[build]
extra_resources = [
  "assets",
  { source = "config/default.json", destination = "config/default.json" },
]
```

source 可以是文件或目录；destination 相对于产物资源目录，且不能与框架
内部路径冲突。

标准库和 pywin32 裁剪默认启用。如果静态导入分析遗漏了动态导入的标准库
模块，请显式添加：

```toml
[build]
include_stdlib = ["sqlite3", "email.parser"]
```

仅在诊断时，可通过 `prune_stdlib = false` 或 `prune_pywin32 = false`
确认是否由裁剪导致。发布前应尽量恢复裁剪并添加精确依赖。

第三方 Python 依赖来自项目/插件声明的依赖，以及对 Python 文件静态扫描
import 的结果：设置 `[build].files` 时只扫描匹配这些模式的文件；未设置时扫描
项目目录，但排除 `tests/`/`test/` 目录和前端 `frontend_dir`（因此 `tests/`
里的 `import pytest` 不会把 pytest 打进 `site-packages`）。动态导入的包可用
`include_packages` 补充，或用 `exclude_packages` 排除。

## 6. 常见故障与修复

| 现象 | 修复方法 |
| --- | --- |
| 找不到 `pywing.toml` | 在项目目录运行或传入 `--path`；不要从 `dist` 中运行。 |
| 缺少 Node/npm | 安装 Node.js，重新打开 shell，然后运行 `npm install` 和 `pyw doctor`。 |
| 开发端口被占用 | 停止其他 Vite/`pyw dev` 进程，或修改 `[build].dev_url`。 |
| 缺少 `dist-frontend/index.html` | 运行 `npm run build` 或不带 `--skip-frontend` 的完整 `pyw build`；检查 `frontend_dist`。 |
| Windows WebView2 启动失败 | 按错误中的链接安装 WebView2 Evergreen 后重试。 |
| Linux 导入 `gi`、GTK 或 WebKit2 失败 | 安装精确的 GTK 3 / WebKit2 4.1 软件包，必要时使用 `--system-site-packages`。 |
| 纯 Wayland 全局快捷键失败 | 这是已声明限制；使用 X11 或提供应用内替代操作。 |
| 只有裁剪后的产物缺模块 | 添加 `include_stdlib`；临时关闭对应裁剪项以确认原因。 |
| 打包应用缺插件 | 检查 `pyw plugin list --path <project> --json`、entry point/包数据，安装后重新构建。 |
| 打包应用缺少有效日志 | 使用 `--console` 重新构建，复现一次并保存输出，再修改其他设置。 |
| macOS 签名/公证失败 | 区分未签名本地验证和带凭据发布验证，不能声称发布门槛已通过。 |

报告问题时，请提供 OS/版本、架构、Python 和软件包版本、准确命令、完整
错误，以及 `pyw dev` 和目录产物是否出现同样故障。

## 7. 发布清单

- [ ] 构建机器上的 `pyw doctor` 通过。
- [ ] 打包前前端和 Python 测试通过。
- [ ] 全新目录产物构建成功。
- [ ] 产物移离源码树后仍能启动。
- [ ] 已安装并记录声明的平台依赖。
- [ ] 已检查平台安装、升级、卸载和用户数据保留。
- [ ] 签名声明与实际签名/公证验证一致。
- [ ] 已记录产物名称、版本、哈希和已知限制。
