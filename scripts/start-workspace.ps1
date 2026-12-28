# Reopen the local 5173 workspace. Never seed, initialize or replace a database.
param([string]$PgBin = 'D:\PostgreSQL\18\bin', [string]$OllamaDir = 'D:\Ollama')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath "$env:LOCALAPPDATA\WebSystemDesign\Workspace5173\workspace.json")) {
    throw 'No saved 5173 workspace for this Windows user. No data was created.'
}
& (Join-Path $PSScriptRoot 'start-ollama.ps1') -InstallDir $OllamaDir
& $python -B -X utf8 -u (Join-Path $root 'backend\workspace.py') $PgBin
if ($LASTEXITCODE -ne 0) { throw 'Workspace exited with an error. Check ports 5173, 60855 and 55173.' }
