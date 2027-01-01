@echo off
rem Build pywing_native.dll into the Python package (no CLR, MSVC only).
rem Usage: scripts\build_native.bat
rem Optional: set VCVARS64 to a vcvars64.bat path to override compiler detection.
setlocal
set ROOT=%~dp0..
set SRC=%ROOT%\native\pywing_native.cpp
set UISRC=%ROOT%\native\pywing_ui.cpp %ROOT%\native\ui\ui_engine.cpp %ROOT%\native\ui\win32_renderer.cpp %ROOT%\native\host\host_win32.cpp
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
set OUT=%ROOT%\src\pywing\platforms\win\bin
if not exist "%SDK%\include\WebView2.h" (
  echo WebView2 SDK headers not found at %SDK%
  echo Run: pwsh scripts/fetch_webview2_sdk.ps1
  exit /b 1
)
if not exist "%OUT%" mkdir "%OUT%"
if not exist "%ROOT%\native\build" mkdir "%ROOT%\native\build"
python "%ROOT%\scripts\write_build_stamp.py" >nul || exit /b 1

if defined VCVARS64 (
  set "VCVARS=%VCVARS64%"
) else (
  for /f "usebackq delims=" %%i in (`powershell -NoProfile -File "%ROOT%\scripts\find_vcvars.ps1"`) do set "VCVARS=%%i"
)
if not exist "%VCVARS%" (
  echo Could not locate vcvars64.bat. Install MSVC build tools or set VCVARS64.
  exit /b 1
)
call "%VCVARS%" >nul || exit /b 1

cd /d "%ROOT%\native\build"
rem /MT matches the launcher: the shim does not depend on MSVCP140/VCRUNTIME140.
cl /nologo /std:c++17 /O2 /EHsc /MT /W3 /LD /I"%SDK%\include" /I"%ROOT%\native\build" /I"%ROOT%\native\include" /I"%ROOT%\native\ui" /I"%ROOT%\native\host" "%SRC%" %UISRC% /Fe:pywing_native.dll /link /LIBPATH:"%SDK%\x64" WebView2Loader.dll.lib user32.lib ole32.lib shell32.lib shlwapi.lib gdi32.lib imm32.lib d3d11.lib d2d1.lib dwrite.lib dxgi.lib || exit /b 1
copy /y pywing_native.dll "%OUT%\" >nul
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul
echo built %OUT%\pywing_native.dll
