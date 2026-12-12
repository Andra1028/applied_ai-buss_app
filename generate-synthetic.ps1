[CmdletBinding()]
param(
    [ValidateRange(1, 100000)][int]$Journeys = 200,
    [ValidateRange(1, 36500)][int]$Days = 21,
    [int]$Seed = 42
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.env')) { throw 'Missing .env. Copy .env.example to .env first.' }
    & docker compose run --build --rm -e "SYNTHETIC_JOURNEYS=$Journeys" -e "SYNTHETIC_DAYS=$Days" -e "SYNTHETIC_SEED=$Seed" synthetic
    if ($LASTEXITCODE -ne 0) { throw "Synthetic generation failed (exit code $LASTEXITCODE)." }
} finally { Pop-Location }
