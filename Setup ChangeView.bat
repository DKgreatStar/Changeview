@echo off
rem Double-click to set up ChangeView on Windows. Run it again any time to update or repair.
setlocal
title Setup ChangeView
rem Never start a program just because it lies in this folder
set "NoDefaultCurrentDirectoryInExePath=1"
rem Do not let Python's installer helper download anything without being asked
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "RC=1"
set "APP=%USERPROFILE%\.changeview\app"
set "APPPY=%APP%\Scripts\python.exe"
if not exist "%~dp0pyproject.toml" goto unzip

echo Setting up ChangeView. This needs an internet connection.
echo.
set "PY="
call :try py -3.12
call :try py -3.13
call :try py -3.14
call :try py -3
call :try python
call :try python3
for %%V in (312 313 314) do call :try "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
if not defined PY goto nopython

"%APPPY%" -P -m pip --version >nul 2>&1
if not errorlevel 1 goto install
echo Making a private space for ChangeView in "%APP%"
%PY% -P -m venv --clear "%APP%"
if errorlevel 1 goto failed

:install
echo Installing ChangeView. This can take a few minutes.
"%APPPY%" -P -m pip install --disable-pip-version-check --quiet "%~dp0."
if errorlevel 1 goto failed
echo.
"%APPPY%" -P -m changeview setup %*
if errorlevel 1 goto end
if "%~1"=="" goto check
set "RC=0"
goto end

:check
echo.
"%APPPY%" -P -m changeview check
if not errorlevel 1 set "RC=0"
goto end

:try
if defined PY exit /b
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) and 'WindowsApps' not in sys.base_prefix else 1)" >nul 2>&1
if not errorlevel 1 set PY=%*
exit /b

:unzip
echo This file must stay in the ChangeView folder, next to the other files.
echo If you downloaded a ZIP file, right-click it, choose "Extract All", and run this from the new folder.
goto end

:nopython
echo Python 3.12 or newer was not found. Python is the free program that ChangeView runs on.
echo.
echo 1. Go to https://www.python.org/downloads/ and install it.
echo 2. Open the Start menu, type cmd, press Enter, type  py install 3.12  and press Enter.
echo    If that says the command is unknown, skip this step.
echo 3. Double-click this file again.
echo.
echo Python from the Microsoft Store does not work for this, because it hides files from other apps.
goto end

:failed
echo.
echo Setting up did not finish. The message above says why. The usual reasons:
echo  - no internet connection
echo  - an AI app is still using ChangeView: close it completely, then try again

:end
echo.
if not defined CHANGEVIEW_NO_PAUSE pause
exit /b %RC%
