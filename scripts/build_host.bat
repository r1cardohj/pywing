@echo off
rem Build the generic pywing native C++ host with an embedded CPython worker thread.
rem Usage: scripts\build_host.bat
setlocal
set ROOT=%~dp0..
set OUT=%ROOT%\native\build\host
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
if not exist "%SDK%\include\WebView2.h" (
  echo WebView2 SDK headers not found at %SDK%
  echo Run: pwsh scripts/fetch_webview2_sdk.ps1
  exit /b 1
)
set PYHOME=C:\Users\houjun\AppData\Roaming\uv\python\cpython-3.12.12-windows-x86_64-none
if defined PYWING_HOST_PYTHON_HOME (
  if exist "%PYWING_HOST_PYTHON_HOME%\include\Python.h" set "PYHOME=%PYWING_HOST_PYTHON_HOME%"
)
if not exist "%PYHOME%\include\Python.h" (
  echo Python 3.12 headers not found under %PYHOME%
  echo Set PYWING_HOST_PYTHON_HOME to a Python 3.12 installation.
  exit /b 1
)
if not exist "%OUT%" mkdir "%OUT%"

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
cl /nologo /std:c++17 /O2 /EHsc /MD /W3 ^
  /I"%SDK%\include" /I"%ROOT%\native\include" /I"%ROOT%\native\ui" /I"%ROOT%\native\host" /I"%PYHOME%\include" ^
  "%ROOT%\native\host\host_win32.cpp" ^
  "%ROOT%\native\host\main_win32.cpp" ^
  "%ROOT%\native\pywing_native.cpp" ^
  "%ROOT%\native\pywing_ui.cpp" ^
  "%ROOT%\native\ui\ui_engine.cpp" ^
  "%ROOT%\native\ui\win32_renderer.cpp" ^
  /Fe:pywing_host.exe ^
  /link /SUBSYSTEM:WINDOWS /LIBPATH:"%PYHOME%\libs" /LIBPATH:"%SDK%\x64" ^
  WebView2Loader.dll.lib user32.lib ole32.lib shell32.lib shlwapi.lib gdi32.lib d3d11.lib d2d1.lib dwrite.lib dxgi.lib imm32.lib python312.lib delayimp.lib /DELAYLOAD:python312.dll || exit /b 1

copy /y "%PYHOME%\python312.dll" "%OUT%\" >nul || exit /b 1
copy /y "%ROOT%\native\host\bootstrap_demo.py" "%OUT%\" >nul || exit /b 1
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul || exit /b 1
if not exist "%ROOT%\src\pywing\platforms\win\bin" mkdir "%ROOT%\src\pywing\platforms\win\bin"
copy /y "%SDK%\x64\WebView2Loader.dll" "%ROOT%\src\pywing\platforms\win\bin\" >nul || exit /b 1
echo built %OUT%\pywing_host.exe
