$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
Set-Location $repo

if (-not (Test-Path '.venv\Scripts\python.exe')) { throw 'Run .\setup_flash_windows.ps1 first.' }
Get-Content '.env' -ErrorAction Stop | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith('#') -and $line.Contains('=')) {
        $parts = $line.Split('=', 2)
        [Environment]::SetEnvironmentVariable($parts[0].Trim(), $parts[1].Trim().Trim([char[]]@('"', "'")), 'Process')
    }
}
$python = Join-Path $repo '.venv\Scripts\python.exe'
$adapter = if ($env:MOMO_FLASH_API_URL) { $env:MOMO_FLASH_API_URL.TrimEnd('/') } else { 'http://127.0.0.1:23865/momo' }
$env:YUE2_API_URL = $adapter

function Test-Ready([string]$Url, [string]$Kind) {
    try {
        $body = Invoke-RestMethod -Uri $Url -TimeoutSec 3
        if ($Kind -eq 'adapter') { return ($body.backend -eq 'flash' -and $body.ready -eq $true) }
        return ($body.readiness -eq 'ready')
    } catch { return $false }
}

if (-not (Test-Ready "$adapter/health" 'adapter')) {
    if ($adapter -ne 'http://127.0.0.1:23865/momo') { throw "Flash adapter unavailable: $adapter" }
    $flashUrl = if ($env:FLASH_URL) { $env:FLASH_URL.TrimEnd('/') } else { 'http://127.0.0.1:23765' }
    if (-not (Test-Ready "$flashUrl/api/info" 'flash')) {
        $binary = if ($env:MOMO_FLASH_BIN) { $env:MOMO_FLASH_BIN } else { Join-Path $HOME '.local\bin\acemusic.exe' }
        if (-not (Test-Path $binary)) { throw 'ACE Music V1 Flash is missing. Run .\setup_flash_windows.ps1 first.' }
        & $binary service start --port 23765
        if ($LASTEXITCODE -ne 0) { throw 'ACE Music V1 Flash did not start.' }
        if (-not (Test-Ready "$flashUrl/api/info" 'flash')) { throw 'Flash service is not ready.' }
    }
    $env:FLASH_URL = $flashUrl
    Start-Process -FilePath $python -WorkingDirectory $repo -ArgumentList @('-m', 'uvicorn', 'flash_adapter.server:app', '--host', '127.0.0.1', '--port', '23865') | Out-Null
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Ready "$adapter/health" 'adapter') { $ready = $true; break }
    }
    if (-not $ready) { throw 'Flash adapter did not become ready.' }
}

$port = if ($env:MOMO_PORT) { $env:MOMO_PORT } else { '64654' }
Write-Host "Momo Song + ACE Music V1 Flash: http://127.0.0.1:$port"
& $python music_server.py
