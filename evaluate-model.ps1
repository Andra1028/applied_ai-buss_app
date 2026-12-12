[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[A-Za-z0-9_.-]+$')]
    [string]$Label,

    [ValidateSet('Auto', 'PostTraining', 'Holdout')]
    [string]$Mode = 'Auto'
)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.env')) {
        throw 'Missing .env. Copy .env.example to .env first.'
    }
    $modelPath = Join-Path $PSScriptRoot "data/models/$Label.joblib"
    if (-not (Test-Path -LiteralPath $modelPath)) {
        throw "Model not found: $modelPath"
    }
    $evaluationMode = switch ($Mode) {
        'PostTraining' { 'post_training' }
        'Holdout' { 'holdout' }
        default { 'auto' }
    }
    & docker compose run --build --rm -e "MODEL_LABEL=$Label" -e "EVALUATION_MODE=$evaluationMode" evaluator
    if ($LASTEXITCODE -ne 0) {
        throw "Evaluation failed (exit code $LASTEXITCODE)."
    }
    Write-Host "Evaluation saved in data/evaluations for model '$Label'."
} finally {
    Pop-Location
}
