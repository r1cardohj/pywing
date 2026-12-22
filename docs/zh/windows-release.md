# Windows 干净机器安装与发布清单

[English](/windows-release)

本页给出可重复的 Windows 流程，用于打包、安装、升级和检查 pywing 应用。
打包路径仅为 **fastbuild**。请用 **python/pip** 安装框架；uv 可选。

安装机不需要 Python、Node.js、C++ 编译器或 Inno Setup。这些工具只属于构建机。

## 机器角色

| 角色 | 需要 | 不需要 |
| --- | --- | --- |
| 构建机 | Python 3.12+、pip、Node.js/npm、本机运行所需的 WebView2 | 默认 `pyw build` 不需要本机 C++ 工具链（使用预编译 launcher）。仅在重建 `pywing_native.dll` 或强制编译 launcher 时需要 MSVC。 |
| 安装包构建 | Inno Setup 6（`ISCC.exe` 在 `PATH` 上，或设置 `ISCC` 环境变量） | — |
| 干净安装机 | 带桌面会话的 Windows 10/11 或 Windows Server；Microsoft Edge WebView2 Evergreen 运行时 | Python、Node.js、Git、Visual Studio、Inno Setup |

Windows 上的 `pyw doctor` 会报告 WebView2。

## 安装机运行前提

1. **WebView2 Evergreen 运行时。** Windows 11 通常已包含。若缺失，启动
   pywing 窗口时会显示：

   ```text
   WebView2 failed to start.

   Install the Microsoft Edge WebView2 Runtime (Evergreen):
   https://developer.microsoft.com/microsoft-edge/webview2/
   ```

   按该页面安装 Evergreen 运行时后再次启动。

2. **Visual C++ 运行库。** 当前源码用静态 CRT（`/MT`）构建
   `pywing_native.dll`，与 launcher 相同。打包应用和 `pyw dev` 都不需要
   在 shim 旁边放置 `MSVCP140.dll` 或 `VCRUNTIME140.dll`，也不需要为
   shim 单独安装 Visual C++ Redistributable。捆绑的 CPython 运行时仍会
   自带 `vcruntime140.dll`，因为 `python.exe` 会导入它。

已发布的 `pywing==0.0.6` 用动态 CRT（`/MD`）构建 `pywing_native.dll`，
并且**不会**捆绑这些 DLL。用 0.0.6 构建的应用在缺少 `MSVCP140.dll` 的
电脑上无法加载原生 shim。

## 构建 ZIP 与安装包

在构建机的空应用目录中：

```bat
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw doctor
pyw build --bundle zip
pyw build --bundle installer
```

默认产物：

- 目录包：`dist\<AppName>-fast\`
- ZIP：`dist\<AppName>.zip`
- 安装包：`dist\<AppName>-setup.exe`

确认构建日志包含 `using prebuilt launcher`。默认构建必须在没有 `cl.exe`
时成功。打包后的 `site-packages\pywing\platforms\win\bin` 应包含
`pywing_native.dll`、`WebView2Loader.dll` 以及该包使用的 launcher 副本；
其中不应包含 `msvcp140.dll` 或 `vcruntime140.dll`。

构建安装包前，在 `pyproject.toml` 中设置 `[project] version`。Inno Setup
的 `AppVersion` 和卸载注册表项使用该值。没有 `pyproject.toml` 时，安装包
版本为 `0.0.0`。

## 干净虚拟机流程

使用全新 Windows 虚拟机或一次性用户配置。记录 Windows 版本、内部版本号、
WebView2 版本和产物哈希。

### 1. 准备安装机

1. 为虚拟机拍摄快照。
2. 确认此机器**不需要** Python、Node.js、`cl.exe` 和 Inno Setup。它们可以不存在。
3. 仅在构建机上运行 `pyw doctor`。
4. 若缺少 WebView2，先启动一次并确认出现上述诊断，再安装 Evergreen 运行时。

### 2. ZIP 安装、启动、卸载

1. 将 ZIP 复制到安装机。
2. 解压到源码树以外的目录。
3. 在仅包含 Windows 系统目录的 `PATH` 下启动 `<AppName>.exe`。
4. 确认原生窗口打开且前端 bridge 在线。
5. 在解压目录之外写入用户数据，例如 `%APPDATA%\<AppName>\settings.json`。
6. 关闭应用并删除解压目录。
7. 确认用户数据文件仍在。

### 3. 安装包安装、启动、卸载

1. 将 `<AppName>-setup.exe` 复制到安装机。
2. 运行安装包（图形界面或 `/VERYSILENT /NORESTART`）。
3. 默认的每用户安装位置：`%LOCALAPPDATA%\Programs\<AppTitle>\`。
4. 确认开始菜单快捷方式、卸载注册表项，以及 `<AppName>.exe` 能在仅含系统
   目录的 `PATH` 下启动。
5. 写入 `%APPDATA%\<AppName>\settings.json`。
6. 从安装目录运行 `unins000.exe`（`/VERYSILENT`）。
7. 确认快捷方式和卸载注册表项已消失。
8. 确认 `%APPDATA%\<AppName>\settings.json` 仍在。
9. 用户自己放进安装目录的文件可能留下；Inno Setup 只删除它安装的文件。

### 4. 就地升级

1. 安装版本 A（例如 `1.0.0`）。
2. 启动，写入 `%APPDATA%\<AppName>\settings.json`，然后退出。
3. 构建版本 B（`1.1.0`），并加入版本 A 没有的标记文件。保持相同的
   `[app].name` / `[app].bundle_id`，使 Inno `AppId` 稳定。
4. 用版本 B 的安装包覆盖版本 A。
5. 确认卸载注册表中的 `DisplayVersion` 为 B，且标记文件存在。
6. 启动版本 B。
7. 确认 `%APPDATA%\<AppName>\settings.json` 未被改动。

不要把应用配置或用户数据放在安装目录下。该目录中的文件会被安装和卸载替换或删除。

### 5. 签名检查

Windows 产物目前**未签名**。`[build].sign`、`signing_identity`、强化运行时、
entitlements 以及 `--no-sign` 作用于 **macOS** 的 `.app` / `.dmg` / `.zip`。

用 PowerShell 检查文件（无需额外工具）：

```powershell
Get-AuthenticodeSignature .\dist\MyApp-setup.exe |
  Format-List Status, StatusMessage, SignerCertificate, Path
```

或使用 Windows SDK：

```bat
signtool verify /pa /v dist\MyApp-setup.exe
signtool verify /pa /v dist\MyApp-fast\MyApp.exe
```

未签名文件的 `Status` 为 `NotSigned`。在启用 Authenticode 之前，把该结果
记入发布记录。

## 签名凭据与步骤

### 当前 Windows 状态

fastbuild 不会对 launcher、`pywing_native.dll`、ZIP 内容或 Inno Setup
安装包做 Authenticode 签名。Windows 发布可以分发未签名产物；首次下载时
SmartScreen 可能发出警告。

### 启用 Authenticode 签名时需要的凭据

不要把这些值放到命令行或日志中：

| 凭据 | 用途 |
| --- | --- |
| 代码签名证书（PFX，或硬件令牌 / 云 HSM） | Authenticode 身份 |
| 证书密码或令牌 PIN | 解锁私钥 |
| RFC 3161 时间戳 URL | 证书过期后签名仍然有效 |
| Windows SDK `signtool.exe` | 签名与校验 |

后续签名步骤建议使用的环境变量：

- `WINDOWS_CERTIFICATE_PFX` — PFX 路径；使用令牌时可省略
- `WINDOWS_CERTIFICATE_PASSWORD` — PFX 密码
- `WINDOWS_TIMESTAMP_URL` — 例如 `http://timestamp.digicert.com`

### 签名步骤（在已有证书时）

1. 按常规构建目录包、ZIP 和安装包。
2. 先签署嵌套的 PE 文件：`pywing_native.dll`、`WebView2Loader.dll`，
   然后是 `<AppName>.exe`。
3. 最后签署 `<AppName>-setup.exe`。
4. 为每个签名加上时间戳（`signtool sign /fd SHA256 /tr <url> /td SHA256`）。
5. 用 `signtool verify /pa /v` 和 `Get-AuthenticodeSignature` 校验。
6. 签名后不要重新构建，也不要解压再打包。

macOS 签名与公证凭据是另一项发布门槛。

## 发布清单

将下列清单复制到发布说明并填写空白项。

- [ ] 构建机：`python -m pip install "pywing==0.1.0rc1"`（uv 可选）
- [ ] `pyw doctor` 退出码为 0（WebView2 可用）
- [ ] 在 `PATH` 中没有 `cl.exe` 时，`pyw build --bundle zip` 成功
- [ ] `pyw build --bundle installer` 成功（构建机已安装 Inno Setup 6）
- [ ] 在干净虚拟机上解压 ZIP，并在仅含系统目录的 `PATH` 下启动
- [ ] 缺少 WebView2 时显示 Evergreen 安装诊断
- [ ] 安装包的安装、启动和卸载成功
- [ ] 就地升级后 `%APPDATA%\<AppName>` 用户数据仍在
- [ ] 记录 launcher、原生 DLL 和安装包的 `Get-AuthenticodeSignature`
- [ ] 记录产物名称、版本、SHA-256、Windows 版本和 WebView2 版本
- [ ] 注明已知缺口（未签名 SmartScreen 提示、安装目录中用户自建文件可能残留）

## 本流程不覆盖的内容

- 未签名下载的 SmartScreen 信誉
- 在配置代码签名证书之前的 Authenticode 签名
- macOS 公证与 Linux 打包
