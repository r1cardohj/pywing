# Thin wrapper — prefer: uv run pauri build --path examples/hello
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
uv run pauri build --path examples\hello --mode onefile
