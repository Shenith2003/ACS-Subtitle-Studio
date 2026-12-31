@echo off
setlocal
pushd "%~dp0"
title Build ACS Subtitle Studio

if not exist ".venv\Scripts\python.exe" (
    echo Run Start-ACS-Studio.cmd once to set up the Windows environment.
    goto failed
)
set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" -B desktop.py
if errorlevel 1 goto failed
"%PYTHON%" -m pip --disable-pip-version-check install -r requirements.txt "pyinstaller==6.22.3"
if errorlevel 1 goto failed
"%PYTHON%" -B -m PyInstaller --noconfirm --workpath ".local-check\freeze" --distpath "dist" studio.spec
if errorlevel 1 goto failed
echo Created "%CD%\dist\ACS Subtitle Studio.exe"
popd
exit /b 0

:failed
echo Build failed. Check the error above.
popd
exit /b 1
