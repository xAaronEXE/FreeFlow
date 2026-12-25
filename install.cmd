@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is required to build or run the Python core.
  echo The packaged Windows app does not need Python. Get Python from https://www.python.org/downloads/
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating the virtual environment...
  python -m venv .venv
  if errorlevel 1 exit /b 1
)
echo Installing Python dependencies...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

echo.
echo Installing the Electron desktop UI...
where npm >nul 2>nul
if errorlevel 1 (
  echo Node.js 20 or newer was not found. Install it from https://nodejs.org/ to run or build the Electron UI.
) else (
  pushd desktop
  call npm install --no-audit --no-fund
  if errorlevel 1 (
    popd
    exit /b 1
  )
  if not exist "node_modules\electron\dist\electron.exe" (
    echo Downloading the Electron runtime...
    call "node_modules\.bin\electron.cmd" --version >nul 2>nul
  )
  popd
)
echo.
echo Installed. Start the app with run.cmd
echo Optional check:  .venv\Scripts\python.exe -m freeflow diagnose
endlocal
