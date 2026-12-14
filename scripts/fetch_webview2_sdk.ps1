# Download the WebView2 native SDK (headers + loader lib) for building the shim.
# Usage: pwsh scripts/fetch_webview2_sdk.ps1 [-Version 1.0.2903.40]
param(
    [string]$Version = "1.0.2903.40"
)

$ErrorActionPreference = "Stop"
$Dest = Join-Path $PSScriptRoot "bench\native\sdk"
$Zip = Join-Path $Dest "wv2.zip"

if (Test-Path (Join-Path $Dest "pkg\build\native\include\WebView2.h")) {
    Write-Host "WebView2 SDK already present at $Dest\pkg"
    exit 0
}

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Write-Host "Downloading Microsoft.Web.WebView2 $Version ..."
Invoke-WebRequest -Uri "https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/$Version" -OutFile $Zip
Expand-Archive -Path $Zip -DestinationPath (Join-Path $Dest "pkg") -Force
Remove-Item $Zip
Write-Host "WebView2 SDK ready at $Dest\pkg"
