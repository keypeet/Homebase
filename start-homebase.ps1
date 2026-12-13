# Launches Homebase locally without unsigned .exe builds (Windows Smart App Control safe).
# 1. Starts FastAPI backend on 127.0.0.1:4985 if not already listening.
# 2. Opens Edge in standalone desktop app mode (--app=http://127.0.0.1:4985).
param(
    [int]$Port = 4985,
    [string]$DataDir = "",
    [switch]$Restart
)

$ErrorActionPreference = 'Stop'
$repoRoot = $PSScriptRoot
$backendDir = Join-Path $repoRoot 'backend'
$venvPython = Join-Path $backendDir '.venv\Scripts\python.exe'
$url = "http://127.0.0.1:$Port"
$healthUrl = "$url/api/health"
$logDir = Join-Path $env:LOCALAPPDATA 'Homebase'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

function Get-BackendHealth {
    try {
        $resp = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 1 -ErrorAction Stop
        if ($resp.status -eq 'ok') { return $resp }
        return $null
    } catch {
        return $null
    }
}

function Test-BackendStale($health) {
    if (-not $health) { return $true }
    if ($null -eq $health.codeMtime) { return $true }

    $epoch = [datetime]'1970-01-01T00:00:00Z'
    $codeLatest = 0.0
    Get-ChildItem -Path (Join-Path $backendDir 'app') -Filter '*.py' -File -ErrorAction SilentlyContinue | ForEach-Object {
        $ts = ($_.LastWriteTimeUtc - $epoch).TotalSeconds
        if ($ts -gt $codeLatest) { $codeLatest = $ts }
    }
    if ($codeLatest -gt ([double]$health.codeMtime + 0.5)) { return $true }

    $distIndex = Join-Path $repoRoot 'dist\index.html'
    if (Test-Path $distIndex) {
        $distTs = ((Get-Item $distIndex).LastWriteTimeUtc - $epoch).TotalSeconds
        $srvDist = if ($null -ne $health.distMtime) { [double]$health.distMtime } else { 0.0 }
        if ($distTs -gt ($srvDist + 0.5)) { return $true }
    }
    return $false
}

function Stop-RunningBackend($health) {
    $pids = @()
    if ($health -and $health.pid) { $pids += [int]$health.pid }
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn -and $conn.OwningProcess) { $pids += [int]$conn.OwningProcess }
    foreach ($targetPid in ($pids | Select-Object -Unique)) {
        if ($targetPid -gt 0) {
            Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
        }
    }
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 150
        if (-not (Get-BackendHealth)) { break }
    }
}

$liveHealth = Get-BackendHealth
if ($liveHealth -and ($Restart -or (Test-BackendStale $liveHealth))) {
    Stop-RunningBackend $liveHealth
    $liveHealth = $null
}

if (-not $liveHealth) {
    if (-not (Test-Path $venvPython)) {
        throw "Backend venv not found at $venvPython. Run: uv sync --directory `"$backendDir`""
    }
    if ($DataDir) {
        $env:HOMEBASE_DATA_DIR = $DataDir
    }
    $env:HOMEBASE_PORT = "$Port"

    $stdoutLog = Join-Path $logDir 'backend.out.log'
    $stderrLog = Join-Path $logDir 'backend.err.log'

    Start-Process -FilePath $venvPython `
        -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port") `
        -WorkingDirectory $backendDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog

    $ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 200
        if (Get-BackendHealth) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        throw "Homebase backend failed to start on $url. Check $stderrLog"
    }
}

$edgeCandidates = @(
    "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
)
$edgeExe = $edgeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($edgeExe) {
    $profileDir = Join-Path $logDir 'EdgeApp'
    Start-Process -FilePath $edgeExe -ArgumentList @(
        "--app=$url",
        "--user-data-dir=$profileDir",
        "--window-size=1280,840"
    )
} else {
    Start-Process $url
}
