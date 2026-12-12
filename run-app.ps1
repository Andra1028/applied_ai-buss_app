[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[A-Za-z0-9_.-]+$')]
    [string]$ModelLabel
)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
$previousModelLabel = $env:MODEL_LABEL
try {
    if (-not (Test-Path -LiteralPath '.env')) {
        throw 'Missing .env. Copy .env.example to .env and configure it first.'
    }

    $modelPath = Join-Path $PSScriptRoot "data/models/$ModelLabel.joblib"
    if (-not (Test-Path -LiteralPath $modelPath)) {
        throw "Model not found: $modelPath"
    }

    $env:MODEL_LABEL = $ModelLabel
    # Compose recreates only services whose configuration changed. Running this
    # script again with the same model therefore keeps the healthy containers up.
    & docker compose up -d collector web analytics
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit code $LASTEXITCODE)."
    }

    $runningLabel = (& docker compose exec -T web printenv MODEL_LABEL).Trim()
    if ($LASTEXITCODE -ne 0 -or $runningLabel -ne $ModelLabel) {
        throw "The web container did not start with model $ModelLabel."
    }

    $ready = $false
    for ($attempt = 1; $attempt -le 15; $attempt++) {
        $savedErrorPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & docker compose exec -T web python -c "import urllib.request; response=urllib.request.urlopen('http://127.0.0.1:8080/', timeout=2); raise SystemExit(0 if response.status == 200 else 1)" 2>&1 | Out-Null
        $ErrorActionPreference = $savedErrorPreference
        if ($LASTEXITCODE -eq 0) {
            $ready = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) {
        throw 'The web container started, but the application did not become ready. Check: docker compose logs web'
    }

    $analyticsReady = $false
    for ($attempt = 1; $attempt -le 15; $attempt++) {
        $savedErrorPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & docker compose exec -T analytics python -c "import urllib.request; response=urllib.request.urlopen('http://127.0.0.1:8081/api/analytics', timeout=2); raise SystemExit(0 if response.status == 200 else 1)" 2>&1 | Out-Null
        $ErrorActionPreference = $savedErrorPreference
        if ($LASTEXITCODE -eq 0) {
            $analyticsReady = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $analyticsReady) {
        throw 'The analytics container started, but did not become ready. Check: docker compose logs analytics'
    }

    # Docker Desktop can report a healthy container shortly before the Windows
    # port forward is ready. Wait for the exact URLs the browser will use.
    $hostReady = $false
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        & curl.exe --noproxy '*' --silent --fail --max-time 2 --output NUL http://127.0.0.1:8080/ 2>$null
        $webHostReady = $LASTEXITCODE -eq 0
        & curl.exe --noproxy '*' --silent --fail --max-time 2 --output NUL http://127.0.0.1:8081/api/analytics 2>$null
        $analyticsHostReady = $LASTEXITCODE -eq 0
        if ($webHostReady -and $analyticsHostReady) {
            $hostReady = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $hostReady) {
        throw 'Containers are healthy, but Docker Desktop did not publish ports 8080 and 8081 on Windows.'
    }

    Write-Host "Application started with model '$ModelLabel'."
    Write-Host 'Open http://127.0.0.1:8080'
    Write-Host 'Analytics: http://127.0.0.1:8081'
} finally {
    if ($null -eq $previousModelLabel) {
        Remove-Item Env:MODEL_LABEL -ErrorAction SilentlyContinue
    } else {
        $env:MODEL_LABEL = $previousModelLabel
    }
    Pop-Location
}
