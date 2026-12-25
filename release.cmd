@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call install.cmd
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" scripts\release_gate.py %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
