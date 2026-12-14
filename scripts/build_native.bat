@echo off
rem Build pauri_native.dll into the Python package (no CLR, MSVC only).
rem Usage: scripts\build_native.bat
setlocal
set ROOT=%~dp0..
set SRC=%ROOT%\native\pauri_native.cpp
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
set OUT=%ROOT%\src\pauri\platforms\win\bin
if not exist "%SDK%\include\WebView2.h" (
  echo WebView2 SDK headers not found at %SDK%
  echo See scripts\bench\native for the NuGet package layout.
  exit /b 1
)
if not exist "%OUT%" mkdir "%OUT%"
if not exist "%ROOT%\native\build" mkdir "%ROOT%\native\build"
call "H:\devtool\vs26\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%ROOT%\native\build"
cl /nologo /std:c++17 /EHsc /MD /W3 /LD /I"%SDK%\include" "%SRC%" /Fe:pauri_native.dll /link /LIBPATH:"%SDK%\x64" WebView2Loader.dll.lib user32.lib ole32.lib shlwapi.lib || exit /b 1
copy /y pauri_native.dll "%OUT%\" >nul
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul
echo built %OUT%\pauri_native.dll
