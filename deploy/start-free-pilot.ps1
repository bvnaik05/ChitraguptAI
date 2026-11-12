$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent
$tools = Join-Path $env:LOCALAPPDATA "ChitraguptAI\tools"
$cloudflared = Join-Path $tools "cloudflared.exe"
$tunnelLog = Join-Path $tools "tunnel.log"
$vercel = Join-Path $env:LOCALAPPDATA "npm-cache\_npx\67eb4586ca667318\node_modules\vercel\dist\vc.js"
$warp = "C:\Program Files\Cloudflare\Cloudflare WARP\warp-cli.exe"

Start-Transcript -Path (Join-Path $tools "startup.log") -Append | Out-Null

foreach ($path in @($cloudflared, $vercel, $warp)) {
    if (-not (Test-Path $path)) { throw "Missing pilot tool: $path" }
}

& $warp connect | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Cloudflare WARP could not connect." }

$keepalive = Get-CimInstance Win32_Process -Filter "name = 'wsl.exe'" |
    Where-Object { $_.CommandLine -match 'sleep infinity' }
if (-not $keepalive) {
    Start-Process -FilePath "wsl.exe" -ArgumentList @("-u", "root", "--exec", "sleep", "infinity") -WindowStyle Hidden
}

$compose = "cd /root/chitragupt-phase8/release && docker compose -f compose.yaml -f deploy/vercel-backend.yaml --env-file /root/chitragupt-phase8/pilot.env up -d --wait api kafka"
try {
    $backend = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -UseBasicParsing -TimeoutSec 5
} catch {
    & wsl.exe -u root --exec bash -lc $compose
    if ($LASTEXITCODE -ne 0) { throw "The Linux pilot backend did not start." }
}

$backend = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -UseBasicParsing -TimeoutSec 10
if ($backend.StatusCode -ne 200) { throw "The pilot backend is not ready." }

if (-not (Get-Process cloudflared -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $cloudflared -ArgumentList @("tunnel", "--url", "http://127.0.0.1:8000", "--no-autoupdate") -RedirectStandardError $tunnelLog -WindowStyle Hidden
}

$origin = $null
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    if (Test-Path $tunnelLog) {
        $logContent = Get-Content $tunnelLog -Raw
        $match = [regex]::Match([string]$logContent, 'https://[a-z0-9-]+\.trycloudflare\.com')
        if ($match.Success) { $origin = $match.Value; break }
    }
    Start-Sleep -Seconds 2
}
if (-not $origin) { throw "Cloudflare did not issue a pilot URL." }

$ready = Invoke-WebRequest -Uri "$origin/health/ready" -UseBasicParsing -TimeoutSec 20
if ($ready.StatusCode -ne 200) { throw "The public pilot backend is not ready." }

$site = "https://chitraguptai.vercel.app/documents"
try {
    $catalog = Invoke-WebRequest -Uri $site -UseBasicParsing -TimeoutSec 25
    if ($catalog.Content.Contains("2024 third amendment")) {
        Write-Output "Pilot ready: $site"
        exit 0
    }
} catch {
    # The current deployment may point to a tunnel from an earlier login.
}

& node $vercel env add CHITRAGUPT_API_ORIGIN --environment preview,production --value $origin --force --yes --no-sensitive --project chitraguptai --scope draw2
if ($LASTEXITCODE -ne 0) { throw "Vercel could not update the backend address." }

& node $vercel deploy --prod --cwd (Join-Path $root "viewer") --scope draw2 --yes --no-color
if ($LASTEXITCODE -ne 0) { throw "Vercel could not deploy the pilot viewer." }

$catalog = Invoke-WebRequest -Uri $site -UseBasicParsing -TimeoutSec 35
if (-not $catalog.Content.Contains("2024 third amendment")) {
    throw "The deployed viewer could not load the reviewed catalog."
}
Write-Output "Pilot ready: $site"
