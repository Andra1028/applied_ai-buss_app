[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & docker compose stop collector
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit code $LASTEXITCODE)."
    }
    Write-Host 'Collector stopped. Collected data remains in the data directory.'
} finally {
    Pop-Location
}
