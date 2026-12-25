# Installs LocalFlow for this user, on a computer without an NVIDIA card. Called by "Install LocalFlow Lite.bat".
param(
    [string]$Folder = '',   # install or update here
    [switch]$Yes,           # ask nothing: update what is there, start with Windows
    [switch]$NoAutostart,
    [switch]$NoShortcuts,
    [switch]$NoStart
)
$ErrorActionPreference = 'Stop'
$program = Join-Path $PSScriptRoot 'program'
$powershell = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"

function Test-LocalFlow($p) { $p -and (Test-Path -LiteralPath (Join-Path $p 'localflow\__init__.py')) }
function Test-FullVersion($p) { Test-Path -Path (Join-Path ([Management.Automation.WildcardPattern]::Escape($p)) '.venv\Lib\site-packages\onnxruntime_gpu-*') }
function Get-LocalFlowVersion($p) {
    if ((Get-Content -Raw -LiteralPath "$p\localflow\__init__.py") -match '__version__\s*=\s*["'']([^"'']+)') { $Matches[1] }
}
function Find-LocalFlow {
    $found = @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' or Name='python.exe'" | ForEach-Object {
        if ("$($_.ExecutablePath) $($_.CommandLine)" -match '([A-Za-z]:\\[^"]*?)\\\.venv\\Scripts\\pythonw?\.exe') { $Matches[1] } })
    $found += Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -eq 'LocalFlow' } |
        ForEach-Object { $_.Actions.WorkingDirectory }
    $found += "$env:USERPROFILE\LocalFlow"
    $found | Where-Object { Test-LocalFlow $_ } | Select-Object -First 1
}

# The names under the e-mails after a call. They go through the app's own settings code, and as environment
# variables, so that accents and quotes arrive as they were typed.
function Get-Names($at) {
    $python = "$at\.venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath "$at\config.yaml")) { return $null }
    Push-Location -LiteralPath $at
    try {
        $json = & $python -c "import json; from localflow import config; c = config.load()['call']; print(json.dumps([str(c.get(k) or '') for k in ('technician', 'team')]))" 2>$null | Select-Object -Last 1
        $names = ConvertFrom-Json $json
        $names
    } catch { } finally { Pop-Location }
}
function Set-Names($at, $technician, $team) {
    $env:LOCALFLOW_TECHNICIAN = $technician
    $env:LOCALFLOW_TEAM = $team
    Push-Location -LiteralPath $at
    try {
        & "$at\.venv\Scripts\python.exe" -c "import os; from localflow import config; c = config.load(); c['call'].update({k: ' '.join(os.environ['LOCALFLOW_' + k.upper()].split()) for k in ('technician', 'team') if 'LOCALFLOW_' + k.upper() in os.environ}); config.save(c)"
        if ($LASTEXITCODE -ne 0) { Write-Host '  Your name could not be saved. Right-click the dot > Call notes > Your name for e-mails.' -ForegroundColor Yellow }
    } finally {
        Pop-Location
        $env:LOCALFLOW_TECHNICIAN = $env:LOCALFLOW_TEAM = $null
    }
}
function Read-Name($question, $now) {
    $hint = if ($now) { "Enter keeps ""$now""" } else { 'Enter skips it' }
    $answer = (Read-Host "  $question ($hint)").Trim()
    if ($answer) { $answer } else { $now }
}
function Get-TeamFile {
    $file = Join-Path $PSScriptRoot 'team.txt'
    if (-not (Test-Path -LiteralPath $file)) { return '' }
    $bytes = [IO.File]::ReadAllBytes($file)
    try { $text = (New-Object Text.UTF8Encoding($false, $true)).GetString($bytes) }  # fails for a file in another encoding
    catch { $text = [Text.Encoding]::Default.GetString($bytes) }
    "$(@($text.TrimStart([char]0xFEFF) -split '\r?\n')[0])".Trim()
}

Write-Host ''
Write-Host "  LocalFlow Lite $(Get-LocalFlowVersion $program), for laptops and PCs without an NVIDIA graphics card" -ForegroundColor White
Write-Host '  Dictation and call captions that stay on your computer.' -ForegroundColor Gray
Write-Host ''
if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {
    Write-Host '  This computer has an ARM processor (Snapdragon). LocalFlow has not been tested on those.' -ForegroundColor Yellow
}
$memory = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
if ($memory -lt 7.5) { Write-Host ('  This computer has {0:n0} GB of memory. 8 GB or more is recommended.' -f $memory) -ForegroundColor Yellow }

$to = if ($Folder) { $Folder } else { Find-LocalFlow }
$update = [bool]($to -and (Test-LocalFlow $to))
if ($update) {
    $to = (Resolve-Path -LiteralPath $to).Path
    if (Test-Path -LiteralPath "$to\.git") {
        Write-Host "  $to is a git checkout. Update it with git pull." -ForegroundColor Yellow
        exit 1
    }
    if (Test-FullVersion $to) {
        Write-Host "  The full LocalFlow, which uses your NVIDIA card, is already in $to" -ForegroundColor Yellow
        Write-Host '  You do not need Lite. To update it, double-click update.bat in that folder.' -ForegroundColor Yellow
        exit 1
    }
    Write-Host "  LocalFlow $(Get-LocalFlowVersion $to) is already in $to"
    Write-Host '  It will be updated. Your settings, history and transcripts stay.'
} else {
    if (-not $to) { $to = "$env:USERPROFILE\LocalFlow" }
    Write-Host "  It will be installed in $to"
    if (Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'NVIDIA' }) {
        Write-Host '  This computer has an NVIDIA card. With 4 GB of video memory or more, the full LocalFlow is faster' -ForegroundColor Yellow
        Write-Host '  and more accurate here: https://github.com/DatafyingTech/LocalFlow#install' -ForegroundColor Yellow
    }
}
Write-Host '  This takes a few minutes and downloads about 1 GB the first time.'
Write-Host ''
if (-not $Yes) {
    if ((Read-Host '  Continue? (y/n)') -notmatch '^[yY]') { exit 1 }
    if (-not $NoAutostart) { $NoAutostart = (Read-Host '  Start LocalFlow with Windows? (y/n)') -notmatch '^[yY]' }
}
$technician, $team = @(Get-Names $to)
$preset = Get-TeamFile
if (-not $Yes) {
    Write-Host ''
    Write-Host '  LocalFlow can draft notes and an e-mail after a call. Which name goes under them?'
    $technician = Read-Name 'Your first and last name' $technician
    if (-not $preset) { $team = Read-Name 'Your team or company' $team }
}
if ($preset) { $team = $preset }
New-Item -ItemType Directory -Path $to -Force | Out-Null
$to = (Resolve-Path -LiteralPath $to).Path

# close it, so that its files can be replaced
$task = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -eq 'LocalFlow' -and $_.Actions.WorkingDirectory -eq $to }
if ($task) { Stop-ScheduledTask -TaskName 'LocalFlow' }
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' or Name='python.exe'" |
    Where-Object { "$($_.ExecutablePath) $($_.CommandLine)".Contains("$to\.venv\") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1

foreach ($part in 'localflow', 'tests', 'tools') {  # program files only, so that no old file is left between the new ones
    if (Test-Path -LiteralPath "$to\$part") { Remove-Item -LiteralPath "$to\$part" -Recurse -Force }
}
Copy-Item -Path (Join-Path $program '*') -Destination $to -Recurse -Force

$start = if ($NoAutostart) { '-NoAutostart' } else { '-Autostart' }
& $powershell -NoProfile -ExecutionPolicy Bypass -File "$to\install.ps1" -Repo $to -CPU -SkipOllama -InstallPython $start
if ($LASTEXITCODE -ne 0) {
    Write-Host ''
    Write-Host '  It did not finish. The reason is above. You can simply start this file again.' -ForegroundColor Red
    exit $LASTEXITCODE
}

if ($technician -or $team) { Set-Names $to $technician $team }

if (-not $NoShortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($place in 'Desktop', 'Programs') {
        $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($place)) 'LocalFlow.lnk'))
        $link.TargetPath = "$to\.venv\Scripts\pythonw.exe"
        $link.Arguments = '-m localflow'
        $link.WorkingDirectory = $to
        $link.Description = 'Dictation and call captions that stay on your computer'
        $link.Save()
    }
}
Write-Host ''
Write-Host "  LocalFlow Lite $(Get-LocalFlowVersion $to) is ready." -ForegroundColor Green
Write-Host '  Look for the small dark dot near the bottom of your screen.'
if ($update) {
    Write-Host '  Click into any text box, hold Ctrl+Win, talk, and let go.'
    Write-Host '  New here? Right-click the dot > Show the tour.'
} else {
    Write-Host '  When it is ready, a short tour starts there and shows you everything.'
}
if (-not $NoStart) {
    if (-not $NoAutostart) { Start-ScheduledTask -TaskName 'LocalFlow' }
    else { Start-Process -FilePath "$to\.venv\Scripts\pythonw.exe" -ArgumentList '-m', 'localflow' -WorkingDirectory $to }
}
