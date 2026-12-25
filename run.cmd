@echo off
setlocal
cd /d "%~dp0"

rem Start the packaged Electron app if it was built, else the Electron dev copy.
if exist "desktop\release\win-unpacked\FreeFlow.exe" (
  start "" "desktop\release\win-unpacked\FreeFlow.exe"
  exit /b 0
)
if exist "desktop\node_modules\electron\dist\electron.exe" (
  start "" "desktop\node_modules\electron\dist\electron.exe" "%~dp0desktop"
  exit /b 0
)
call "%~dp0install.cmd"
if errorlevel 1 exit /b 1
if exist "desktop\node_modules\electron\dist\electron.exe" (
  start "" "desktop\node_modules\electron\dist\electron.exe" "%~dp0desktop"
) else (
  echo Could not find the Electron runtime. Install Node.js 20 or newer and run install.cmd again.
  exit /b 1
)
endlocal
