[CmdletBinding()]
param([switch]$FollowLogs)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.env')) { throw 'Missing .env. Copy .env.example to .env and configure Tranzy credentials.' }
    & docker compose up --build -d collector
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed (exit code $LASTEXITCODE)." }
    Write-Host 'Collector started. View logs with: docker compose logs -f collector'
    if ($FollowLogs) {
        & docker compose logs -f collector
        if ($LASTEXITCODE -ne 0) { throw "Could not follow logs (exit code $LASTEXITCODE)." }
    }
} finally { Pop-Location }
