# Removes LocalFlow from this computer. Called by "Uninstall LocalFlow.bat" in the LocalFlow folder.
param([Parameter(Mandatory)][string]$Folder, [switch]$Yes)
$ErrorActionPreference = 'Stop'
$at = (Resolve-Path -LiteralPath $Folder).Path.TrimEnd('\')
# only ever a folder that LocalFlow was installed into, never a drive or the user's own folder
if (-not (Test-Path -LiteralPath "$at\localflow\__init__.py") -or -not (Test-Path -LiteralPath "$at\.venv\pyvenv.cfg") -or
    $at -eq $env:USERPROFILE -or (Split-Path $at -Parent) -eq '') { Write-Host "$at is not a LocalFlow folder. Nothing was removed."; exit 1 }
$mine = 'localflow', 'tests', 'tools', 'docs', 'models', '.venv', 'packaging', '.pytest_cache', 'config.yaml', 'config.example.yaml', 'history.jsonl', 'localflow.log', 'llm_trial.json',
    'README.md', 'CHANGELOG.md', 'CODE_OF_CONDUCT.md', 'CONTRIBUTING.md', 'LICENSE', 'SECURITY.md', 'doctor.bat', 'install.bat', 'install.ps1',
    'run.bat', 'run.ps1', 'update.bat', 'uninstall-autostart.bat', 'Uninstall LocalFlow.bat',
    'requirements.txt', 'requirements-cpu.txt', 'requirements-dev.txt', 'requirements-whisper.txt'
Write-Host ''
Write-Host "  This removes LocalFlow from $at"
Write-Host '  with its settings, its dictation history, its speech models and the AI model for call notes.'
Write-Host "  Your call transcripts and notes stay in $env:LOCALAPPDATA\LocalFlow\calls"
Write-Host ''
if (-not $Yes -and (Read-Host '  Remove it? (y/n)') -notmatch '^[yY]') { Write-Host '  Nothing was removed.'; exit 1 }

$task = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -eq 'LocalFlow' -and $_.Actions.WorkingDirectory -eq $at }
if ($task) { Stop-ScheduledTask -TaskName 'LocalFlow'; Unregister-ScheduledTask -TaskName 'LocalFlow' -Confirm:$false }
$python = "$at\.venv\Scripts\python.exe"
Push-Location -LiteralPath $at
try { & $python -c "from localflow import explorer_menu as m; m.is_enabled() and m.disable()" 2>$null } catch { }
Pop-Location
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' or Name='python.exe'" |
    Where-Object { "$($_.ExecutablePath) $($_.CommandLine)".Contains("$at\.venv\") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Desktop', 'Programs') {
    $link = Join-Path ([Environment]::GetFolderPath($place)) 'LocalFlow.lnk'
    if ((Test-Path -LiteralPath $link) -and $shell.CreateShortcut($link).WorkingDirectory -eq $at) { Remove-Item -LiteralPath $link -Force }
}
foreach ($name in $mine) {
    if (Test-Path -LiteralPath "$at\$name") { Remove-Item -LiteralPath "$at\$name" -Recurse -Force }
}
Get-ChildItem -LiteralPath $at -Force -Filter 'config.yaml*' | Remove-Item -Force
$notes = "$env:LOCALAPPDATA\LocalFlow\notes-model"
if (Test-Path -LiteralPath $notes) { Remove-Item -LiteralPath $notes -Recurse -Force }
if (@(Get-ChildItem -LiteralPath $at -Force).Count) { Write-Host "  LocalFlow is gone. Files that are not part of it were left in $at" }
else { Remove-Item -LiteralPath $at -Force; Write-Host '  LocalFlow is gone.' }
