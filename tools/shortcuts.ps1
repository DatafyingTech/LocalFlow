<#
The shortcuts that open LocalFlow, with its icon. Both installers call this, and the app does with -Repair
(localflow/shortcuts.py), so that they all make the same ones.

  powershell -NoProfile -ExecutionPolicy Bypass -File tools\shortcuts.ps1 -Places Programs,Desktop
  ...                                                                     -Repair

-Places   makes "LocalFlow" in the Start menu (Programs) and on the desktop (Desktop). One that opens another copy of
          LocalFlow that still exists is left alone.
-Repair   gives our icon to shortcuts to this copy that have none of their own, pinned ones too. Makes no new ones.
#>
param([string]$Folder = "", [string]$Places = "", [switch]$Repair, [string]$In = "")  # -In: a folder to use instead, for the tests
$ErrorActionPreference = "Stop"
if (-not $Folder) { $Folder = Split-Path -Parent (Split-Path -Parent $PSCommandPath) }
$at = (Resolve-Path -LiteralPath $Folder).Path.TrimEnd("\")
$icon = "$at\localflow\localflow.ico"
$shell = New-Object -ComObject WScript.Shell

function Test-Ours($link) {
    $link.WorkingDirectory.TrimEnd("\") -eq $at -or $link.TargetPath.StartsWith("$at\", [StringComparison]::OrdinalIgnoreCase)
}

foreach ($place in $Places -split "," | Where-Object { $_ }) {
    $file = Join-Path $(if ($In) { $In } else { [Environment]::GetFolderPath($place) }) "LocalFlow.lnk"
    $link = $shell.CreateShortcut($file)
    if ((Test-Path -LiteralPath $file) -and -not (Test-Ours $link) -and $link.TargetPath -and (Test-Path -LiteralPath $link.TargetPath)) { continue }
    $link.TargetPath = "$at\.venv\Scripts\pythonw.exe"
    $link.Arguments = "-m localflow"
    $link.WorkingDirectory = $at
    $link.Description = "Dictation and call captions that stay on your computer"
    $link.IconLocation = "$icon,0"
    $link.Save()
}

if ($Repair) {
    $folders = if ($In) { $In } else {
        [Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"),
        "$env:APPDATA\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"
    }
    foreach ($file in Get-ChildItem -LiteralPath $folders -Filter "*.lnk" -ErrorAction SilentlyContinue) {
        $link = $shell.CreateShortcut($file.FullName)
        if ((Test-Ours $link) -and "$($link.IconLocation)" -match "^\s*(,.*)?$") {
            $link.IconLocation = "$icon,0"
            $link.Save()
        }
    }
}
