$ErrorActionPreference = "Stop"

$tools = Join-Path $env:LOCALAPPDATA "ChitraguptAI\tools"
$key = Join-Path $tools "tunnl_ed25519"
$knownHosts = Join-Path $tools "tunnl_known_hosts"
$tunnelLog = Join-Path $tools "tunnl.log"
$tunnelErrors = Join-Path $tools "tunnl-error.log"
$originFile = Join-Path $tools "origin.txt"

Start-Transcript -Path (Join-Path $tools "startup.log") -Append | Out-Null

foreach ($path in @($key, $knownHosts)) {
    if (-not (Test-Path $path)) { throw "Missing pilot tool: $path" }
}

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

function Start-PilotTunnel {
    $arguments = @(
        "-n", "-T", "-i", $key,
        "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=$knownHosts",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "ServerAliveInterval=30",
        "-o", "ServerAliveCountMax=3",
        "-o", "ExitOnForwardFailure=yes",
        "-R", "80:127.0.0.1:8000",
        "stable@proxy.tunnl.gg", "output=json"
    )
    Start-Process -FilePath "ssh.exe" -ArgumentList $arguments -RedirectStandardOutput $tunnelLog -RedirectStandardError $tunnelErrors -WindowStyle Hidden | Out-Null
}

$tunnel = Get-CimInstance Win32_Process -Filter "name = 'ssh.exe'" |
    Where-Object { $_.CommandLine -match 'stable@proxy\.tunnl\.gg' }
if (-not $tunnel) { Start-PilotTunnel }

$origin = if (Test-Path $originFile) { (Get-Content $originFile -Raw).Trim() } else { $null }
$ready = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    if (-not $origin -and (Test-Path $tunnelLog)) {
        $logContent = Get-Content $tunnelLog -Raw
        if ($logContent) {
            $match = [regex]::Match($logContent, 'https://[a-z0-9-]+\.tunnl\.gg')
            if ($match.Success) {
                $origin = $match.Value
                Set-Content -Path $originFile -Value $origin
            }
        }
    }
    if ($origin) {
        try {
            $response = Invoke-WebRequest -Uri "$origin/health/ready" -Headers @{ "tunnl-skip-browser-warning" = "1" } -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200 -and $response.Content.Contains('"ready"')) { $ready = $true; break }
        } catch {
            if ($attempt -eq 10) {
                Get-CimInstance Win32_Process -Filter "name = 'ssh.exe'" |
                    Where-Object { $_.CommandLine -match 'stable@proxy\.tunnl\.gg' } |
                    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
                Start-PilotTunnel
            }
        }
    }
    Start-Sleep -Seconds 2
}
if (-not $ready) { throw "The stable public pilot backend is not ready." }
Write-Output "Pilot backend ready: $origin"
