@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo Python not found.
  echo Install it from https://www.python.org/downloads/ and enable "Add python.exe to PATH".
  pause
  exit /b 1
)

python scripts\wbclean.py serve
pause
