# Build the Vue app, then serve it with disposable PostgreSQL data on localhost.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'start-ollama.ps1')

Push-Location (Join-Path $root 'frontend')
try {
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
} finally {
    Pop-Location
}

Push-Location (Join-Path $root 'backend')
$previousBin = $env:PG_BIN
try {
    if (-not $env:PG_BIN) { $env:PG_BIN = 'D:\PostgreSQL\18\bin' }
    & .\.venv\Scripts\python.exe -B -X utf8 -u -m tests.preview_sources --qa
    if ($LASTEXITCODE -ne 0) { throw 'QA preview failed.' }
} finally {
    $env:PG_BIN = $previousBin
    Pop-Location
}
