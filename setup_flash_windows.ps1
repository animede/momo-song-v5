param([switch]$SkipFlashDownload, [switch]$WithLocalImages)
$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
Set-Location $repo

if (-not (Test-Path '.venv\Scripts\python.exe')) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required for Momo Song.' }
}
$python = Join-Path $repo '.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Momo Song dependency installation failed.' }
if ($WithLocalImages) {
    & $python -m pip install -r requirements-image.txt
    if ($LASTEXITCODE -ne 0) { throw 'Local image dependency installation failed.' }
}

if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }

if (-not $SkipFlashDownload) {
    $installer = Join-Path $env:TEMP ("acemusic-install-{0}.ps1" -f [guid]::NewGuid())
    try {
        Invoke-WebRequest 'https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/latest/download/install.ps1' -OutFile $installer
        Unblock-File $installer
        # The official installer verifies the published checksum of acemusic.exe.
        & $installer
        if ($LASTEXITCODE -ne 0) { throw 'ACE Music V1 Flash installation failed.' }
    } finally {
        Remove-Item $installer -ErrorAction SilentlyContinue
    }
}
Write-Host 'Setup complete. Set LLM and IMAGE_BACKEND in .env, then run .\start_flash_windows.ps1.'
