param([string]$InstallDir = 'D:\Ollama')

$ErrorActionPreference = 'Stop'
$exe = Join-Path $InstallDir 'bin\ollama.exe'
$endpoint = 'http://127.0.0.1:11434/api/version'
function Get-LocalOllamaVersion {
    $response = curl.exe --noproxy '*' --silent --fail --max-time 2 $endpoint
    if ($LASTEXITCODE -eq 0) { ($response | ConvertFrom-Json).version }
}

$version = Get-LocalOllamaVersion
if ($version) {
    Write-Output "Ollama $version already running on port 11434. Existing settings unchanged."
    return
}

if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "Start your existing Ollama service, or specify the standalone directory containing bin\ollama.exe."
}
$env:OLLAMA_MODELS = Join-Path $InstallDir 'models'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$logDir = Join-Path $InstallDir 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$log = Join-Path $logDir 'server.log'
$server = Start-Process -FilePath $exe -ArgumentList 'serve' -WorkingDirectory (Split-Path $exe) -WindowStyle Hidden -PassThru `
    -RedirectStandardError $log -RedirectStandardOutput (Join-Path $logDir 'stdout.log')

for ($attempt = 0; $attempt -lt 30; $attempt++) {
    Start-Sleep -Milliseconds 500
    if ($server.HasExited) { break }
    $version = Get-LocalOllamaVersion
    if ($version) {
        Write-Output "Ollama $version ready on 127.0.0.1:11434 (PID $($server.Id))"
        return
    }
}
throw "Ollama did not start. Check $log"
