@echo off
rem Build the native WebView2 spike (MSVC, no CLR involved).
setlocal
set SRC=%~dp0
set SDK=%SRC%sdk\pkg\build\native
set OUT=%SRC%build
if not exist "%OUT%" mkdir "%OUT%"
call "H:\devtool\vs26\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%OUT%"
cl /nologo /std:c++17 /EHsc /MT /W3 /LD /I"%SDK%\include" "%SRC%pywing_native.cpp" /Fe:pywing_native.dll /link /LIBPATH:"%SDK%\x64" WebView2Loader.dll.lib user32.lib ole32.lib || exit /b 1
copy /y "%SDK%\x64\WebView2Loader.dll" "%OUT%\" >nul
echo built %OUT%\pywing_native.dll
