@echo off
setlocal
pushd "%~dp0"
title ACS Subtitle Studio

if exist ".venv\Scripts\python.exe" goto run
echo Creating the local ACS Subtitle Studio environment...
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 goto python312
py -3.11 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if not errorlevel 1 goto python311

:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python -c "import struct,sys; assert (3,11) <= sys.version_info[:2] <= (3,12) and struct.calcsize('P') == 8" >nul 2>nul
if errorlevel 1 goto no_python
python -m venv ".venv"
goto created

:python312
py -3.12 -m venv ".venv"
goto created

:python311
py -3.11 -m venv ".venv"

:created
if errorlevel 1 goto failed

:run
if /i "%~1"=="--no-browser" goto console
if /i "%~2"=="--no-browser" goto console
if /i "%~1"=="--help" goto console
if /i "%~1"=="-h" goto console
".venv\Scripts\python.exe" -B desktop.py
if errorlevel 1 goto failed
start "" ".venv\Scripts\pythonw.exe" -B app.py %*
if errorlevel 1 goto failed
popd
exit /b 0

:console
".venv\Scripts\python.exe" -u app.py %*
if errorlevel 1 goto failed
popd
exit /b 0

:no_python
echo Install 64-bit Python 3.12 or 3.11 from https://www.python.org/downloads/windows/
echo Include pip and Tcl/Tk, and enable the Python launcher or Add Python to PATH.
pause
popd
exit /b 1

:failed
echo Check the message above and reopen Start-ACS-Studio.cmd.
pause
popd
exit /b 1
