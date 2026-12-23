@echo off
rem Looks Jarvis over and writes "Jarvis check.md". Nothing is clicked, played or downloaded.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" check.py) else (py -3 check.py)
echo.
pause
