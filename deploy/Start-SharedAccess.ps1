$ErrorActionPreference = 'Stop'
$afriRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$afriPython = Join-Path $afriRoot '.venv\Scripts\python.exe'
$afriTunnel = Join-Path $afriRoot 'tools\cloudflared.exe'
Set-Location -LiteralPath $afriRoot

if (-not (Test-Path -LiteralPath $afriPython -PathType Leaf)) {
    throw 'Run setup.cmd in africast-energy-platform before starting the gateway.'
}
if (-not (Test-Path -LiteralPath $afriTunnel -PathType Leaf)) {
    throw 'Follow deploy/CLOUDFLARED_SETUP.md to install cloudflared.exe.'
}
if (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 8000 -InformationLevel Quiet)) {
    throw 'Start the AfriCast application on port 8000 first.'
}
if (Test-NetConnection -ComputerName 127.0.0.1 -Port 8010 -InformationLevel Quiet) {
    throw 'Port 8010 is already in use. Check the existing gateway before starting another.'
}
if (-not $env:AFRICAST_VIEWER_PASSWORD) {
    $env:AFRICAST_VIEWER_PASSWORD = 'AfriCast-' + [guid]::NewGuid().ToString('N')
}
if (-not $env:AFRICAST_EDITOR_PASSWORD) {
    $env:AFRICAST_EDITOR_PASSWORD = 'AfriCast-' + [guid]::NewGuid().ToString('N')
}
$env:AFRICAST_GATEWAY_HOST = '127.0.0.1'
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = Join-Path $afriRoot 'backend'
$afriGateway = Start-Process -FilePath $afriPython -ArgumentList '-m','server.access' -WorkingDirectory (Join-Path $afriRoot 'backend') -WindowStyle Hidden -PassThru
$afriGatewayReady = $false
for ($afriAttempt = 0; $afriAttempt -lt 20; $afriAttempt++) {
    $afriGateway.Refresh()
    if ($afriGateway.HasExited) {
        throw 'The gateway exited during startup. Check the project Python dependencies.'
    }
    try {
        $afriResponse = Invoke-WebRequest -Uri 'http://127.0.0.1:8010/access/login' -TimeoutSec 1 -UseBasicParsing
        if ($afriResponse.StatusCode -eq 200) {
            $afriGatewayReady = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 250
    }
}
if (-not $afriGatewayReady) {
    Stop-Process -Id $afriGateway.Id -ErrorAction SilentlyContinue
    throw 'The gateway did not become ready on port 8010.'
}
Write-Host ('Viewer password: ' + $env:AFRICAST_VIEWER_PASSWORD)
Write-Host ('Editor password: ' + $env:AFRICAST_EDITOR_PASSWORD)
Write-Host 'Keep these access codes private. Passwords are held in process environment only.'
Write-Host 'The temporary HTTPS address appears below. Keep this process running.'
& $afriTunnel tunnel --url http://127.0.0.1:8010 --protocol http2 --no-autoupdate
