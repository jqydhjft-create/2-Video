@echo off
setlocal
REM Legacy compatibility entrypoint. Prefer open_app.cmd.
powershell -ExecutionPolicy Bypass -File "%~dp0scripts\open_app.ps1"
endlocal
