@echo off
title Remove LocalFlow
rem It runs from a copy, because this folder is about to go.
copy /y "%~dp0tools\uninstall.ps1" "%TEMP%\LocalFlow-uninstall.ps1" >nul
cd /d "%TEMP%"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\LocalFlow-uninstall.ps1" -Folder "%~dp0." & pause & exit /b
