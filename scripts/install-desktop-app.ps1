<#
.SYNOPSIS
    Install Desktop and Start Menu shortcuts for Homebase.
#>
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $PSScriptRoot 'launch-app.pyw'
$icon = Join-Path $PSScriptRoot 'homebase-icon.ico'
$pythonw = Join-Path $root 'backend\.venv\Scripts\pythonw.exe'

if (-not (Test-Path -LiteralPath $pythonw)) {
    throw "Backend pythonw.exe not found at $pythonw. Run: uv sync --directory `"$root\backend`""
}
if (-not (Test-Path -LiteralPath $launcher)) {
    throw "Launcher not found at $launcher"
}

$desktopDir = [Environment]::GetFolderPath('Desktop')
$startMenuDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'

foreach ($oldDir in @($desktopDir, $startMenuDir)) {
    $oldLnk = Join-Path $oldDir 'PlainMark.lnk'
    if (Test-Path -LiteralPath $oldLnk) {
        Remove-Item -LiteralPath $oldLnk -Force
        Write-Host "Removed old shortcut: $oldLnk"
    }
}

$targets = @(
    (Join-Path $desktopDir 'Homebase.lnk'),
    (Join-Path $startMenuDir 'Homebase.lnk')
)

$wsh = New-Object -ComObject WScript.Shell
foreach ($lnkPath in $targets) {
    $parent = Split-Path -Parent $lnkPath
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $sc = $wsh.CreateShortcut($lnkPath)
    $sc.TargetPath = $pythonw
    $sc.Arguments = "`"$launcher`""
    $sc.WorkingDirectory = $root
    if (Test-Path -LiteralPath $icon) {
        $sc.IconLocation = "$icon,0"
    }
    $sc.Description = 'Homebase — Local Project Workspace'
    $sc.WindowStyle = 7
    $sc.Save()
    Write-Host "Created shortcut: $lnkPath"
}

Write-Host "Tip: Open Start Menu, search 'Homebase', right-click -> Pin to taskbar."
