@echo off
rem Build the generic pywing native C++ host (loads CPython dynamically at runtime).
rem Usage: scripts\build_host.bat [output_exe_path]
rem Optional: set VCVARS64 to override compiler detection.
setlocal
set ROOT=%~dp0..
set OUT=%ROOT%\native\build\host
set DEST=%~f1
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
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

cd /d "%OUT%"
cl /nologo /std:c++17 /O2 /EHsc /MT /W3 ^
  /I"%SDK%\include" /I"%ROOT%\native\build" /I"%ROOT%\native\include" /I"%ROOT%\native\ui" /I"%ROOT%\native\host" ^
  "%ROOT%\native\host\host_win32.cpp" ^
  "%ROOT%\native\host\main_win32.cpp" ^
  "%ROOT%\native\pywing_native.cpp" ^
  "%ROOT%\native\pywing_ui.cpp" ^
  "%ROOT%\native\ui\ui_engine.cpp" ^
  "%ROOT%\native\ui\win32_renderer.cpp" ^
  /Fe:pywing_host.exe ^
  /link /SUBSYSTEM:WINDOWS /LIBPATH:"%SDK%\x64" ^
  WebView2Loader.dll.lib user32.lib ole32.lib shell32.lib shlwapi.lib gdi32.lib d3d11.lib d2d1.lib dwrite.lib dxgi.lib imm32.lib || exit /b 1

if defined DEST (
  for %%d in ("%DEST%") do if not exist "%%~dpd" mkdir "%%~dpd"
  copy /y "%OUT%\pywing_host.exe" "%DEST%" >nul || exit /b 1
)
copy /y "%ROOT%\native\host\bootstrap_demo.py" "%OUT%\" >nul || exit /b 1
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul || exit /b 1
if not exist "%ROOT%\src\pywing\platforms\win\bin" mkdir "%ROOT%\src\pywing\platforms\win\bin"
copy /y "%SDK%\x64\WebView2Loader.dll" "%ROOT%\src\pywing\platforms\win\bin\" >nul || exit /b 1
echo built %OUT%\pywing_host.exe
if defined DEST echo copied to %DEST%
