# Thin wrapper — prefer: uv run pywing build --path examples/hello
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
uv run pywing build --path examples\hello --mode onefile
