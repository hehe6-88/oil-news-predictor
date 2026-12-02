<<<<<<< HEAD
# Host the Oil News Predictor on this computer and make it reachable from the internet.
#
#   powershell -ExecutionPolicy Bypass -File host_public.ps1
#
# Starts app.py (waitress, listening on 127.0.0.1:8050 only, so it doesn't clash with a local run on 5000) and a Cloudflare quick tunnel, which gives a
# public https://<random>.trycloudflare.com address. Nothing on the router or the Windows firewall is opened:
# the tunnel makes an outgoing connection to Cloudflare, and visitors reach the app through it.
# The address changes every time this script starts. Press Ctrl+C to stop both.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) { $cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
if (-not (Test-Path $python)) { throw "Python venv not found at $python" }
if (-not (Test-Path $cloudflared)) { throw "cloudflared not found. Install it with: winget install Cloudflare.cloudflared" }

$logDir = Join-Path $env:TEMP "oil-news-host"
New-Item -ItemType Directory -Force $logDir | Out-Null
$appLog = Join-Path $logDir "app.log"; $appErr = Join-Path $logDir "app.err.log"
$cfLog = Join-Path $logDir "cloudflared.log"; $cfErr = Join-Path $logDir "cloudflared.err.log"

$port = 8050
$app = $null; $tunnel = $null
try {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Stop whatever is using it (an earlier run of this script?) and try again."
    }
    $env:PORT = "$port"
    Write-Host "Starting the app (loading the model takes a few seconds)..."
    $app = Start-Process $python -ArgumentList "app.py" -NoNewWindow -PassThru `
        -RedirectStandardOutput $appLog -RedirectStandardError $appErr
    $up = $false
    for ($i = 0; $i -lt 90 -and -not $up; $i++) {
        Start-Sleep -Seconds 1
        if ($app.HasExited) { throw "The app stopped. See $appErr" }
        try { Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true } catch {}
    }
    if (-not $up) { throw "The app did not start within 90 s. See $appErr" }
    Write-Host "App running on http://127.0.0.1:$port"

    # Cloudflare's free quick tunnels are sometimes refused for a moment ("status 429"); retry a few times.
    $url = $null
    for ($attempt = 1; $attempt -le 5 -and -not $url; $attempt++) {
        Write-Host "Opening the Cloudflare tunnel (attempt $attempt of 5)..."
        $tunnel = Start-Process $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$port" `
            -NoNewWindow -PassThru -RedirectStandardOutput $cfLog -RedirectStandardError $cfErr
        for ($i = 0; $i -lt 60 -and -not $url -and -not $tunnel.HasExited; $i++) {
            Start-Sleep -Seconds 1
            $m = Select-String -Path $cfErr, $cfLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue |
                 Select-Object -First 1
            if ($m) { $url = $m.Matches[0].Value }
        }
        if (-not $url) {
            if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force }
            $reason = (Get-Content $cfErr -ErrorAction SilentlyContinue | Select-Object -Last 1)
            Write-Host "  Tunnel not ready: $reason"
            if ($attempt -lt 5) { Start-Sleep -Seconds 20 }
        }
    }
    if (-not $url) { throw "Cloudflare did not give a public URL after 5 attempts. See $cfErr" }

    Write-Host ""
    Write-Host "  Public URL:  $url" -ForegroundColor Green
    Write-Host "  Anyone with this link can use the site while this window stays open. Press Ctrl+C to stop."
    Write-Host ""
    while (-not $app.HasExited -and -not $tunnel.HasExited) { Start-Sleep -Seconds 2 }
    Write-Host "A process stopped. Logs: $logDir"
}
finally {
    foreach ($p in @($tunnel, $app)) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
    Write-Host "Stopped."
}
=======
# Host the Oil News Predictor on this computer and make it reachable from the internet.
#
#   powershell -ExecutionPolicy Bypass -File host_public.ps1
#
# Starts app.py (waitress, listening on 127.0.0.1:8050 only, so it doesn't clash with a local run on 5000) and a Cloudflare quick tunnel, which gives a
# public https://<random>.trycloudflare.com address. Nothing on the router or the Windows firewall is opened:
# the tunnel makes an outgoing connection to Cloudflare, and visitors reach the app through it.
# The address changes every time this script starts. Press Ctrl+C to stop both.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $cloudflared) { $cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe" }
if (-not (Test-Path $python)) { throw "Python venv not found at $python" }
if (-not (Test-Path $cloudflared)) { throw "cloudflared not found. Install it with: winget install Cloudflare.cloudflared" }

$logDir = Join-Path $env:TEMP "oil-news-host"
New-Item -ItemType Directory -Force $logDir | Out-Null
$appLog = Join-Path $logDir "app.log"; $appErr = Join-Path $logDir "app.err.log"
$cfLog = Join-Path $logDir "cloudflared.log"; $cfErr = Join-Path $logDir "cloudflared.err.log"

$port = 8050
$app = $null; $tunnel = $null
try {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $port is already in use. Stop whatever is using it (an earlier run of this script?) and try again."
    }
    $env:PORT = "$port"
    Write-Host "Starting the app (loading the model takes a few seconds)..."
    $app = Start-Process $python -ArgumentList "app.py" -NoNewWindow -PassThru `
        -RedirectStandardOutput $appLog -RedirectStandardError $appErr
    $up = $false
    for ($i = 0; $i -lt 90 -and -not $up; $i++) {
        Start-Sleep -Seconds 1
        if ($app.HasExited) { throw "The app stopped. See $appErr" }
        try { Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 2 | Out-Null; $up = $true } catch {}
    }
    if (-not $up) { throw "The app did not start within 90 s. See $appErr" }
    Write-Host "App running on http://127.0.0.1:$port"

    # Cloudflare's free quick tunnels are sometimes refused for a moment ("status 429"); retry a few times.
    $url = $null
    for ($attempt = 1; $attempt -le 5 -and -not $url; $attempt++) {
        Write-Host "Opening the Cloudflare tunnel (attempt $attempt of 5)..."
        $tunnel = Start-Process $cloudflared -ArgumentList "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$port" `
            -NoNewWindow -PassThru -RedirectStandardOutput $cfLog -RedirectStandardError $cfErr
        for ($i = 0; $i -lt 60 -and -not $url -and -not $tunnel.HasExited; $i++) {
            Start-Sleep -Seconds 1
            $m = Select-String -Path $cfErr, $cfLog -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue |
                 Select-Object -First 1
            if ($m) { $url = $m.Matches[0].Value }
        }
        if (-not $url) {
            if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force }
            $reason = (Get-Content $cfErr -ErrorAction SilentlyContinue | Select-Object -Last 1)
            Write-Host "  Tunnel not ready: $reason"
            if ($attempt -lt 5) { Start-Sleep -Seconds 20 }
        }
    }
    if (-not $url) { throw "Cloudflare did not give a public URL after 5 attempts. See $cfErr" }

    Write-Host ""
    Write-Host "  Public URL:  $url" -ForegroundColor Green
    Write-Host "  Anyone with this link can use the site while this window stays open. Press Ctrl+C to stop."
    Write-Host ""
    while (-not $app.HasExited -and -not $tunnel.HasExited) { Start-Sleep -Seconds 2 }
    Write-Host "A process stopped. Logs: $logDir"
}
finally {
    foreach ($p in @($tunnel, $app)) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force } }
    Write-Host "Stopped."
}
>>>>>>> ed4d44a02d58d1dfcf4d04a97288165fc8126b68
