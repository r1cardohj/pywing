# Thin wrapper — prefer: uv run pyw build --path examples/hello
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
uv run pyw build --path examples\hello --mode onefile
