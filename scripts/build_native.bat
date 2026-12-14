@echo off
rem Build pyw_native.dll into the Python package (no CLR, MSVC only).
rem Usage: scripts\build_native.bat
setlocal
set ROOT=%~dp0..
set SRC=%ROOT%\native\pyw_native.cpp
set SDK=%ROOT%\scripts\bench\native\sdk\pkg\build\native
set OUT=%ROOT%\src\pyw\platforms\win\bin
if not exist "%SDK%\include\WebView2.h" (
  echo WebView2 SDK headers not found at %SDK%
  echo See scripts\bench\native for the NuGet package layout.
  exit /b 1
)
if not exist "%OUT%" mkdir "%OUT%"
if not exist "%ROOT%\native\build" mkdir "%ROOT%\native\build"
call "H:\devtool\vs26\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%ROOT%\native\build"
cl /nologo /std:c++17 /EHsc /MD /W3 /LD /I"%SDK%\include" "%SRC%" /Fe:pyw_native.dll /link /LIBPATH:"%SDK%\x64" WebView2Loader.dll.lib user32.lib ole32.lib shlwapi.lib || exit /b 1
copy /y pyw_native.dll "%OUT%\" >nul
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul
echo built %OUT%\pyw_native.dll
