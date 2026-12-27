@echo off
rem Build the small pywing fast-bundle launcher (MSVC, GUI subsystem).
rem Usage: scripts\build_launcher.bat [output.exe] [resources.rc] [build_dir]
rem Optional: set VCVARS64 to a vcvars64.bat path to override compiler detection.
setlocal
rem Resolve ROOT to an absolute path (script lives in <repo>/scripts).
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "SRC=%ROOT%\native\launcher\main.cpp"
set "OUT=%ROOT%\src\pywing\platforms\win\bin\pywing-launcher.exe"
rem Expand optional args to absolute paths before cd'ing into BUILD_DIR.
if not "%~1"=="" set "OUT=%~f1"
set "RC="
set "DEFAULT_ICON="
if not "%~2"=="" set "RC=%~f2"
set "BUILD_DIR=%ROOT%\native\build"
if not "%~3"=="" set "BUILD_DIR=%~f3"
for %%F in ("%OUT%") do set "OUT_DIR=%%~dpF"
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"
if not exist "%ROOT%\src\pywing\platforms\win\bin" mkdir "%ROOT%\src\pywing\platforms\win\bin"
if not exist "%BUILD_DIR%" mkdir "%BUILD_DIR%"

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

cd /d "%BUILD_DIR%"
if not defined RC (
  set "DEFAULT_ICON=%ROOT%\src\pywing\assets\icon.ico"
  set "RC=%BUILD_DIR%\default-launcher.rc"
)
if defined DEFAULT_ICON (
  setlocal EnableDelayedExpansion
  >"%RC%" echo 1 ICON "!DEFAULT_ICON:\=/!"
  endlocal
)
if defined RC (
  rc /nologo /fo "%BUILD_DIR%\launcher.res" "%RC%" || exit /b 1
  cl /nologo /std:c++17 /EHsc /O2 /MT /DUNICODE /D_UNICODE "%SRC%" "%BUILD_DIR%\launcher.res" /Fe:"%OUT%" /link /SUBSYSTEM:WINDOWS /ENTRY:wWinMainCRTStartup shell32.lib user32.lib || exit /b 1
) else (
  cl /nologo /std:c++17 /EHsc /O2 /MT /DUNICODE /D_UNICODE "%SRC%" /Fe:"%OUT%" /link /SUBSYSTEM:WINDOWS /ENTRY:wWinMainCRTStartup shell32.lib user32.lib || exit /b 1
)
echo built %OUT%
