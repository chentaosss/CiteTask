# Windows PowerShell 5.1 / PowerShell 7. The demo never reads backend/.env.
param(
    [switch]$NoModel,
    [switch]$Verify,
    [ValidateRange(1024,65535)][int]$Port = 5173,
    [string]$PgBin = $env:PG_BIN,
    [string]$OllamaDir = 'D:\Ollama'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Install the backend virtual environment first (see README).'
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'frontend\node_modules\vite\bin\vite.js'))) {
    throw 'Run npm.cmd ci in frontend first.'
}
if (-not $PgBin) {
    $PgBin = @('D:\PostgreSQL\18\bin', 'C:\Program Files\PostgreSQL\18\bin') |
        Where-Object { Test-Path -LiteralPath (Join-Path $_ 'initdb.exe') } | Select-Object -First 1
}
if (-not $PgBin) { throw 'Set -PgBin to the PostgreSQL bin directory.' }
$PgBin = (Resolve-Path -LiteralPath $PgBin).Path
foreach ($name in 'initdb.exe', 'pg_ctl.exe', 'psql.exe', 'postgres.exe') {
    if (-not (Test-Path -LiteralPath (Join-Path $PgBin $name) -PathType Leaf)) {
        throw "Missing PostgreSQL program: $name"
    }
}
$previousBin = $env:PG_BIN
$previewArgs = @('--sql-demo', '--port', [string]$Port)
if ($Verify) { $previewArgs += '--verify' }
if ($NoModel) {
    $previewArgs += '--no-model'
} else {
    & (Join-Path $PSScriptRoot 'start-ollama.ps1') -InstallDir $OllamaDir
}
Push-Location (Join-Path $root 'backend')
try {
    $env:PG_BIN = $PgBin
    & $python -B -X utf8 -u -m tests.preview_split @previewArgs
    if ($LASTEXITCODE -ne 0) { throw 'Demo startup failed. Check PostgreSQL, pgvector, the selected Vite port and local models.' }
} finally {
    $env:PG_BIN = $previousBin
    Pop-Location
}
