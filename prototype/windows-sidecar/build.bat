@echo off
rem Build the isolated native-host + Python-sidecar prototype.
setlocal
set ROOT=%~dp0..\..
set SRC=%~dp0host.cpp
set OUT=%~dp0build
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
if not exist "%SDK%\include\WebView2.h" (
  echo WebView2 SDK headers not found. Run: pwsh scripts/fetch_webview2_sdk.ps1
  exit /b 1
)
if not exist "%OUT%" mkdir "%OUT%"
if defined VCVARS64 (
  set "VCVARS=%VCVARS64%"
) else (
  for /f "usebackq delims=" %%i in (`powershell -NoProfile -File "%ROOT%\scripts\find_vcvars.ps1"`) do set "VCVARS=%%i"
)
if not exist "%VCVARS%" (
  echo Could not locate vcvars64.bat. Install MSVC or set VCVARS64.
  exit /b 1
)
call "%VCVARS%" >nul || exit /b 1
cd /d "%OUT%"
cl /nologo /std:c++17 /EHsc /O2 /MT /W3 /DUNICODE /D_UNICODE "%SRC%" /Fe:"%OUT%\pywing-sidecar.exe" /link /SUBSYSTEM:WINDOWS /ENTRY:wWinMainCRTStartup user32.lib ole32.lib shell32.lib advapi32.lib || exit /b 1
copy /y "%ROOT%\src\pywing\platforms\win\bin\pywing_native.dll" "%OUT%\" >nul || exit /b 1
copy /y "%ROOT%\src\pywing\platforms\win\bin\WebView2Loader.dll" "%OUT%\" >nul || exit /b 1
echo built %OUT%\pywing-sidecar.exe
