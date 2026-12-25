@echo off
title LocalFlow setup
if not exist "%~dp0program\install.ps1" (
  echo.
  echo Please extract the ZIP first: right-click it, choose "Extract All", and start this file from there.
  echo.
  pause
  exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
echo.
pause
