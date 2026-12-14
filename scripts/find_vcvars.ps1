# Print the vcvars64.bat path of the newest Visual Studio (incl. prerelease).
# Used by scripts/build_native.bat so no VS path is hard-coded.
$ErrorActionPreference = "Stop"
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path $vswhere)) {
    $vswhere = "$env:ProgramFiles\Microsoft Visual Studio\Installer\vswhere.exe"
}
if (-not (Test-Path $vswhere)) { exit 0 }

$installation = & $vswhere -prerelease -all -latest -products * -property installationPath
if ($installation) {
    Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
}
