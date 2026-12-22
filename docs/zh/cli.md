# CLI 参考

[English](/cli)

本页说明当前版本提供的 `pyw` 命令。稳定性标记遵循
[0.1 API 稳定性契约](/zh/api-stability)。人类可读的 CLI 文本不是解析接口；
成功退出码为 `0`，失败为非零。文档化的 `--json` schema 允许新增字段。

使用 pip 安装（uv 可选）：

```bash
python -m pip install "pywing==0.1.0rc1"
# 可选：uv add "pywing==0.1.0rc1"
```

安装后可使用 `pyw --help` 和 `pyw --version`。

| 命令 | 稳定性 | 用途 |
| --- | --- | --- |
| `pyw init` | 稳定 | 在当前目录生成脚手架 |
| `pyw new` | 稳定 | 在新的子目录中生成脚手架 |
| `pyw dev` | 稳定 | 运行 Vite 与 Python 后端 |
| `pyw build` | 稳定 | 构建前端并用 fastbuild 打包 |
| `pyw plugin new` | 稳定 | 生成本地或可分发插件 |
| `pyw plugin list` | 稳定 | 列出内置插件与项目配置 |
| `pyw doctor` | 稳定 | 只读的环境与项目诊断 |

需要加载项目的命令会从当前目录向上查找 `pywing.toml`，除非传入 `--path`。

## `pyw init`

```bash
pyw init [--name TEXT]
```

把 Vite + `src-pywing` 脚手架写入**当前目录**。默认应用名是目录名。已存在的
脚手架路径不会被覆盖；`.gitignore` 会合并写入。

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

如果当前目录已有需要保留的文件，请改用 `pyw new`。

## `pyw new`

```bash
pyw new NAME [--path DIRECTORY]
```

创建 `DIRECTORY/NAME`（父目录默认为 `.`），布局与 `init` 相同。目标目录必须
尚不存在。`NAME` 中的空格会变成连字符。

```bash
pyw new my-app
cd my-app
npm install
pyw dev
```

新应用包含 `pywing.toml`、`package.json`、Vite 文件、`src/` 和
`src-pywing/main.py`。若缺少 `node_modules`，第一次 `pyw dev` 会执行
`npm install`。

## `pyw dev`

```bash
pyw dev [--path DIRECTORY] [--reload/--no-reload]
```

读取 `pywing.toml`，启动 `[build]` 中的前端命令（模板默认在
`http://127.0.0.1:5173` 运行 Vite，并启用 `strictPort`），然后运行 Python
入口。默认 `--reload` 会在后端文件变化时重启 Python；前端修改由 Vite HMR
处理。`--no-reload` 只在当前进程中运行一次入口。

支持 Windows、macOS 和 Linux。Linux 需要 GTK 3 与 WebKitGTK 4.1，已声明环境见
[Linux Preview 矩阵](/zh/linux-preview)。找不到 `pywing.toml`，或 `dev_url`
端口已被占用时，命令会失败。

## `pyw build`

```bash
pyw build [--path DIRECTORY] [--console/--no-console]
          [--bundle dir|app|dmg|zip|installer]
          [--skip-frontend] [--no-sign]
```

除非指定 `--skip-frontend`，否则先运行 `[build].before_build_command`
（模板为 `npm run build`），再用 **fastbuild** 打包。

| `--bundle` | 平台 |
| --- | --- |
| `dir`（默认） | Windows、macOS、Linux |
| `app`、`dmg` | 仅 macOS |
| `zip` | macOS 与 Windows |
| `installer` | 仅 Windows |

`--console` 会在 Windows 以及 macOS `.app` 包上附加控制台。`--no-sign` 跳过
macOS 签名与公证。Linux 目录包在运行时仍需要系统 GTK 3 与 WebKitGTK 4.1。

完整的维护示例流程、额外资源、裁剪与故障修复见
[打包与故障排查指南](/zh/packaging)。Windows ZIP 与安装包验证、升级检查和
签名检查见 [Windows 发布清单](/zh/windows-release)。稳定的 `[app]` /
`[build]` 键见[稳定性契约](/zh/api-stability)。

## `pyw plugin new`

```bash
pyw plugin new NAME [--path DIRECTORY] [--ts/--js] [--package]
```

不带 `--package` 时，向已加载项目写入本地插件：

- `src-pywing/plugins/<name>.py`
- `src/plugins/<name>.js` 或 `.ts`
- 在 `pywing.toml` 中写入 `[plugins.<name>] factory = "plugins.<name>:create"`

连字符会变成下划线。内置插件名和重复名称会被拒绝。`--ts` / `--js` 选择包装
语言；存在 `tsconfig.json` 时默认生成 TypeScript。

带 `--package` 时，在 `--path` 或当前目录生成可分发目录
`pywing-plugin-<name>/`。详见 [编写插件](/zh/plugins) 和
[插件 API](/zh/plugin-api)。

```bash
pyw plugin new my-tool
pyw plugin new github --package
python -m pip install -e ./pywing-plugin-github
```

## `pyw plugin list`

```bash
pyw plugin list [--path DIRECTORY] [--json]
```

打印内置插件；找到项目时还会打印每个已配置插件的状态。没有项目时，文本输出
仍会列出内置插件，`--json` 中 `"project"` 为 `null`。

`--json` schema：

```json
{
  "builtins": [{ "name": "clipboard", "description": "..." }],
  "project": null
}
```

或者 `"project": { "root": "...", "plugins": [ ... ] }`。每一行插件包含
`name`、`kind`、`enabled`、`configured`、`options`、`factory`、`module`、
`resolution` 和 `description`。

## `pyw doctor`

```bash
pyw doctor [--path DIRECTORY] [--json]
```

只读检查操作系统、Python、pip、可选的 uv、Node/npm、fastbuild、缓存、独立
构建运行时、平台 WebView；找到项目时还会检查
`pywing.toml`、应用入口、`npm install`、开发端口、插件和构建就绪状态。
家目录路径和常见密钥赋值会被脱敏。uv 是可选的：未安装时状态为 `skip`，
不算失败。

任一检查的 `"status"` 为 `"fail"` 时退出码为 `1`。仅有警告时仍退出 `0`。

`--json` schema（`schema_version` 为 1）：

```json
{
  "schema_version": 1,
  "platform": "linux",
  "checks": [
    {
      "id": "python",
      "name": "Python",
      "status": "ok",
      "detail": "3.12.3 (...)",
      "fix": null
    }
  ],
  "summary": { "ok": 1, "warn": 0, "fail": 0, "skip": 0 },
  "ok": true
}
```

`status` 为 `ok`、`warn`、`fail`、`skip` 之一。`fix` 为字符串或 `null`。
检查 `id` 可用于脚本；允许新增检查项。

## 项目发现与配置

`dev`、`build`、`doctor`、本地模式的 `plugin new` 以及 `plugin list` 会在
`--path` 中查找 `pywing.toml`，或从当前目录向上查找。配置无效时，错误信息
包含文件路径、键名和修复提示。

内置插件需要**显式启用**。新脚手架不会自动打开 `clipboard`、`dialogs`、
`notifications`、`single_instance` 或 `global_shortcut`，需要写到
`[plugins]` 下。
