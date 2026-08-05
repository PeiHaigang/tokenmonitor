# Build & package script for AI Token Monitor (spec §8.2, §15).
# Usage: .\scripts\build.ps1
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "==> Creating venv (if needed)"
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install -q --upgrade pip
.\.venv\Scripts\python.exe -m pip install -q -e ".[dev]"

Write-Host "==> Type check"
.\.venv\Scripts\python.exe -m mypy src; if ($LASTEXITCODE -ne 0) { Write-Warning "mypy reported issues" }

Write-Host "==> Lint"
.\.venv\Scripts\python.exe -m ruff check src; if ($LASTEXITCODE -ne 0) { Write-Warning "ruff reported issues" }

Write-Host "==> Tests"
.\.venv\Scripts\python.exe -m pytest -q

Write-Host "==> PyInstaller"
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m PyInstaller packaging/ai_token_monitor.spec --noconfirm

Write-Host "==> Done. Distributable at dist/AiTokenMonitor/"
