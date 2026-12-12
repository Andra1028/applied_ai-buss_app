[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet('real', 'synthetic')][string]$Source,
    [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9_.-]+$')][string]$Label,
    [ValidateRange(1, 1000)][double]$ArrivalRadius = 50
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.env')) { throw 'Missing .env. Copy .env.example to .env first.' }
    $radius = $ArrivalRadius.ToString([System.Globalization.CultureInfo]::InvariantCulture)
    & docker compose run --build --rm -e "DATA_SOURCE=$Source" -e "MODEL_LABEL=$Label" -e "ARRIVAL_RADIUS_M=$radius" trainer
    if ($LASTEXITCODE -ne 0) { throw "Training failed (exit code $LASTEXITCODE)." }
    Write-Host "Model saved as $Label. Set MODEL_LABEL=$Label in .env and recreate the web service to use it."
} finally { Pop-Location }
