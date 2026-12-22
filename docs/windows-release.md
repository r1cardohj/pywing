# Windows clean-machine install and release checklist

English | [中文](/zh/windows-release)

This page is the repeatable Windows procedure for packaging, installing,
upgrading, and inspecting pywing apps. Packaging is **fastbuild-only**.
Install the framework with **python/pip**; uv is optional.

The install machine does not need Python, Node.js, a C++ compiler, or Inno
Setup. Those tools belong on the build machine.

## Machine roles

| Role | Required | Not required |
| --- | --- | --- |
| Build machine | Python 3.12+, pip, Node.js/npm, WebView2 for local runs | Local C++ toolchain for a default `pyw build` (prebuilt launcher). MSVC is only needed to rebuild `pywing_native.dll` or to force-compile a launcher. |
| Installer build | Inno Setup 6 (`ISCC.exe` on `PATH`, or the `ISCC` environment variable) | — |
| Clean install machine | Windows 10/11 or Windows Server with a desktop session; Microsoft Edge WebView2 Evergreen Runtime | Python, Node.js, Git, Visual Studio, Inno Setup |

`pyw doctor` reports WebView2 on Windows.

## Runtime prerequisites on the install machine

1. **WebView2 Evergreen Runtime.** Windows 11 usually includes it. If it is
   missing, launching a pywing window shows:

   ```text
   WebView2 failed to start.

   Install the Microsoft Edge WebView2 Runtime (Evergreen):
   https://developer.microsoft.com/microsoft-edge/webview2/
   ```

   Install the Evergreen Runtime from that page, then launch the app again.

2. **Visual C++ runtime.** Current sources build `pywing_native.dll` with
   the static CRT (`/MT`), matching the launcher. Packaged apps and
   `pyw dev` do not need `MSVCP140.dll` or `VCRUNTIME140.dll` beside the
   shim, and they do not need a separate Visual C++ Redistributable
   install for the shim. The bundled CPython runtime still ships its own
   `vcruntime140.dll` because `python.exe` imports it.

Published `pywing==0.0.6` builds `pywing_native.dll` with the dynamic CRT
(`/MD`) and does **not** bundle those DLLs. Apps built with 0.0.6 fail to
load the native shim on a PC that lacks `MSVCP140.dll`.

## Build ZIP and installer artifacts

On the build machine, from a clean app directory:

```bat
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw doctor
pyw build --bundle zip
pyw build --bundle installer
```

Default outputs:

- directory bundle: `dist\<AppName>-fast\`
- ZIP: `dist\<AppName>.zip`
- installer: `dist\<AppName>-setup.exe`

Confirm the build log contains `using prebuilt launcher`. A default build
must succeed with `cl.exe` absent. The packaged
`site-packages\pywing\platforms\win\bin` directory should contain
`pywing_native.dll`, `WebView2Loader.dll`, and the launcher copy used by
the bundle; it should not contain `msvcp140.dll` or `vcruntime140.dll`.

Set `[project] version` in `pyproject.toml` before building an installer.
The Inno Setup `AppVersion` and the uninstall registry entry use that value.
Without `pyproject.toml`, the installer version is `0.0.0`.

## Clean-VM procedure

Use a fresh Windows VM or a disposable user profile. Record the Windows
edition, build number, WebView2 version, and artifact hashes.

### 1. Prepare the install machine

1. Snapshot the VM.
2. Confirm Python, Node.js, `cl.exe`, and Inno Setup are **not** required
   on this machine. They may be absent.
3. Run `pyw doctor` only on the build machine.
4. If WebView2 is missing, launch once and confirm the diagnostic above,
   then install the Evergreen Runtime.

### 2. ZIP install, launch, uninstall

1. Copy the ZIP to the install machine.
2. Extract it to a folder outside any source tree.
3. Start `<AppName>.exe` with a `PATH` that contains only Windows system
   directories.
4. Confirm the native window opens and the frontend bridge comes online.
5. Write a user-data file outside the extract folder, for example
   `%APPDATA%\<AppName>\settings.json`.
6. Close the app and delete the extract folder.
7. Confirm the user-data file is still present.

### 3. Installer install, launch, uninstall

1. Copy `<AppName>-setup.exe` to the install machine.
2. Run the installer (GUI or `/VERYSILENT /NORESTART`).
3. Default per-user location:
   `%LOCALAPPDATA%\Programs\<AppTitle>\`.
4. Confirm the Start Menu shortcut, uninstall registry entry, and that
   `<AppName>.exe` launches with a system-only `PATH`.
5. Write `%APPDATA%\<AppName>\settings.json`.
6. Run `unins000.exe` from the install directory (`/VERYSILENT`).
7. Confirm the shortcut and uninstall registry entry are gone.
8. Confirm `%APPDATA%\<AppName>\settings.json` is still present.
9. Files the user created inside the install directory may remain; Inno
   Setup removes files it installed.

### 4. In-place upgrade

1. Install version A (for example `1.0.0`).
2. Launch, write `%APPDATA%\<AppName>\settings.json`, then quit.
3. Build version B (`1.1.0`) with a marker file that version A does not
   contain. Keep the same `[app].name` / `[app].bundle_id` so the Inno
   `AppId` stays stable.
4. Run the version B installer over version A.
5. Confirm the uninstall registry `DisplayVersion` is B and the marker
   file is present.
6. Launch version B.
7. Confirm `%APPDATA%\<AppName>\settings.json` is unchanged.

Do not store application configuration or user data under the install
directory. Files there are replaced or removed by install and uninstall.

### 5. Signature inspection

Windows artifacts are currently **unsigned**. `[build].sign`,
`signing_identity`, hardened runtime, entitlements, and `--no-sign` apply
to **macOS** `.app` / `.dmg` / `.zip` builds.

Inspect a file with PowerShell (no extra tools):

```powershell
Get-AuthenticodeSignature .\dist\MyApp-setup.exe |
  Format-List Status, StatusMessage, SignerCertificate, Path
```

Or, with the Windows SDK:

```bat
signtool verify /pa /v dist\MyApp-setup.exe
signtool verify /pa /v dist\MyApp-fast\MyApp.exe
```

An unsigned file reports `Status: NotSigned`. Record that result with the
release until Authenticode signing is enabled.

## Signing credentials and steps

### Current Windows status

fastbuild does not Authenticode-sign the launcher, `pywing_native.dll`,
ZIP contents, or the Inno Setup installer. A Windows release can ship
unsigned artifacts; SmartScreen may warn on first download.

### Credentials required when Authenticode signing is enabled

Keep these off the command line and out of logs:

| Credential | Purpose |
| --- | --- |
| Code-signing certificate (PFX, or a hardware token / cloud HSM) | Authenticode identity |
| Certificate password, or token PIN | Unlock the private key |
| RFC 3161 timestamp URL | Keep signatures valid after the cert expires |
| Windows SDK `signtool.exe` | Sign and verify |

Suggested environment variables for a future signing step:

- `WINDOWS_CERTIFICATE_PFX` — path to the PFX, or omit when using a token
- `WINDOWS_CERTIFICATE_PASSWORD` — PFX password
- `WINDOWS_TIMESTAMP_URL` — for example `http://timestamp.digicert.com`

### Signing steps (when a certificate is available)

1. Build the directory bundle, ZIP, and installer as usual.
2. Sign nested PE files first: `pywing_native.dll`, `WebView2Loader.dll`,
   then `<AppName>.exe`.
3. Sign `<AppName>-setup.exe` last.
4. Timestamp every signature (`signtool sign /fd SHA256 /tr <url> /td SHA256`).
5. Verify with `signtool verify /pa /v` and `Get-AuthenticodeSignature`.
6. Do not rebuild or unzip/rezip after signing.

macOS signing and notarization credentials are a separate release gate.

## Release checklist

Copy this list into the release notes and fill in the blanks.

- [ ] Build machine: `python -m pip install "pywing==0.1.0rc1"` (uv optional)
- [ ] `pyw doctor` exits 0 (WebView2 present)
- [ ] `pyw build --bundle zip` succeeds with no `cl.exe` on `PATH`
- [ ] `pyw build --bundle installer` succeeds (Inno Setup 6 on the build machine)
- [ ] ZIP extracted on a clean VM launches with a system-only `PATH`
- [ ] Missing WebView2 shows the Evergreen install diagnostic
- [ ] Installer install, launch, and uninstall succeed
- [ ] In-place upgrade keeps `%APPDATA%\<AppName>` user data
- [ ] `Get-AuthenticodeSignature` recorded for the launcher, native DLL, and installer
- [ ] Artifact names, versions, SHA-256 hashes, Windows edition, and WebView2 version recorded
- [ ] Known gaps (unsigned SmartScreen prompt, leftover user-created files in the install directory) noted

## What this procedure does not cover

- Consumer SmartScreen reputation for unsigned downloads
- Authenticode signing until a code-signing certificate is configured
- macOS notarization and Linux packaging
