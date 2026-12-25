@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call install.cmd
  if errorlevel 1 exit /b 1
)
echo Installing PyInstaller...
".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 exit /b 1
echo Generating icons...
".venv\Scripts\python.exe" scripts\make_icons.py
if errorlevel 1 exit /b 1
pushd desktop
call npm install --no-audit --no-fund
if errorlevel 1 (
  popd
  exit /b 1
)
call npm run dist
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" (
  echo Desktop build failed with exit code %RC%.
  exit /b %RC%
)
echo.
echo Done. The installer is in desktop\release\FreeFlow-Setup-*.exe
endlocal
