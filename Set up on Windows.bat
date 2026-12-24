@echo off
rem Gets everything Jarvis needs into this folder, makes the shortcut "Jarvis" in it, and starts him. Safe to run again.
rem The work is done by windows\setup.ps1. For automatic tests, -Unattended asks nothing and doesn't start him.
setlocal DisableDelayedExpansion
title Setting up Jarvis
if not exist "%~dp0windows\setup.ps1" goto alone
if not exist "%~dp0jarvis\app.py" goto alone

rem A newer PowerShell may have left its own list of modules here, which this one can't use
set "PSModulePath="
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\setup.ps1" %*
set "result=%errorlevel%"
if not "%~1"=="" exit /b %result%
echo.
pause
exit /b %result%

:alone
echo The rest of Jarvis isn't next to this file.
echo.
echo If you opened it inside the zip file: close this window, right-click the zip file, choose "Extract All",
echo and double-click "Set up on Windows" in the new folder.
echo.
if "%~1"=="" pause
exit /b 1
