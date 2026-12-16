@echo off
rem Build the small pywing fast-bundle launcher (MSVC, GUI subsystem).
rem Usage: scripts\build_launcher.bat
rem Optional: set VCVARS64 to a vcvars64.bat path to override compiler detection.
setlocal
set ROOT=%~dp0..
set SRC=%ROOT%\native\launcher\main.cpp
set OUT=%ROOT%\src\pywing\platforms\win\bin\pywing-launcher.exe
if not exist "%ROOT%\native\build" mkdir "%ROOT%\native\build"
if not exist "%ROOT%\src\pywing\platforms\win\bin" mkdir "%ROOT%\src\pywing\platforms\win\bin"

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
cl /nologo /std:c++17 /EHsc /O2 /MT /DUNICODE /D_UNICODE "%SRC%" /Fe:"%OUT%" /link /SUBSYSTEM:WINDOWS /ENTRY:wWinMainCRTStartup shell32.lib user32.lib || exit /b 1
echo built %OUT%
