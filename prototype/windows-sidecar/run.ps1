param(
    [string]$Bundle = "",
    [switch]$Build,
    [switch]$ConfigureOnly,
    [switch]$BenchmarkUrl
)

$ErrorActionPreference = "Stop"
$Prototype = Split-Path -Parent $MyInvocation.MyCommand.Path
$Repo = (Resolve-Path (Join-Path $Prototype "..\..")).Path
$BuildDir = Join-Path $Prototype "build"

if ($Build) {
    & (Join-Path $Prototype "build.bat")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ($Bundle) {
    $BundlePath = (Resolve-Path $Bundle).Path
    $WebViewData = Join-Path $env:TEMP "pywing\webview2"
    $Python = Join-Path $BundlePath "runtime\python.exe"
    $Entry = Join-Path $BundlePath "app\src-pywing\main.pyc"
    $Frontend = Join-Path $BundlePath "app\dist-frontend"
    $ImportPath = @(
        (Join-Path $BundlePath "app\site-packages"),
        (Join-Path $BundlePath "app\site-packages\win32"),
        (Join-Path $BundlePath "app\site-packages\win32\lib"),
        (Join-Path $BundlePath "app\site-packages\Pythonwin")
    ) -join ";"
} else {
    $WebViewData = Join-Path $BuildDir "webview2-data"
    $Python = Join-Path $Repo ".venv\Scripts\python.exe"
    $Entry = Join-Path $Repo "examples\hello\src-pywing\main.py"
    $Frontend = Join-Path $Repo "examples\hello\dist-frontend"
    $ImportPath = (Join-Path $Repo "src")
}

$Values = [ordered]@{
    python = $Python
    sidecar = Join-Path $Prototype "sidecar.py"
    entry = $Entry
    frontend = $Frontend
    bridge = Join-Path $Repo "src\pywing\assets\bridge.js"
    shim = Join-Path $BuildDir "pywing_native.dll"
    pythonpath = $ImportPath
    user_data = $WebViewData
}
$Lines = foreach ($Item in $Values.GetEnumerator()) {
    "$($Item.Key)=$($Item.Value)"
}
$Utf8 = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines((Join-Path $BuildDir "sidecar.conf"), $Lines, $Utf8)

if ($BenchmarkUrl) {
    if (-not $Bundle) {
        throw "-BenchmarkUrl requires -Bundle"
    }
    $ProjectConfig = Join-Path $BundlePath "app\pywing.toml"
    $ConfigText = [System.IO.File]::ReadAllText($ProjectConfig)
    $ConfigText = $ConfigText.Replace(
        'url = "pywing://localhost/"',
        'url = "pywing://localhost/?benchmark=1"'
    )
    [System.IO.File]::WriteAllText($ProjectConfig, $ConfigText, $Utf8)
}

if (-not $ConfigureOnly) {
    & (Join-Path $BuildDir "pywing-sidecar.exe")
    exit $LASTEXITCODE
}
