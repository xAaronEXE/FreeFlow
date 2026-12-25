@echo off
setlocal
cd /d "%~dp0"

rem Rebuild FreeFlow brand assets: SVG sources -> PNG exports -> desktop icons/fonts.
rem Needs the dev tools fonttools and Pillow: .venv\Scripts\python.exe -m pip install fonttools pillow

if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Run install.cmd first.
  exit /b 1
)

".venv\Scripts\python.exe" scripts\make_brand_svgs.py || goto :fail

pushd desktop
if not exist "node_modules\.bin\electron.cmd" (
  echo Electron not found in desktop\node_modules. Run install.cmd first.
  popd
  exit /b 1
)
call "node_modules\.bin\electron.cmd" "..\scripts\render_brand.js" || goto :fail_pop
popd

".venv\Scripts\python.exe" scripts\make_icons.py || goto :fail
echo Brand assets rebuilt.
exit /b 0

:fail_pop
popd
:fail
echo Brand build failed.
exit /b 1
