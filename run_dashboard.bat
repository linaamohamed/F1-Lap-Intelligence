@echo off
rem Double-click to start the F1 Lap Intelligence dashboard.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_dashboard.ps1" %*
pause
