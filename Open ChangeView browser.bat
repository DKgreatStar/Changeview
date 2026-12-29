@echo off
rem Opens the separate browser window that the AI can use for web pages.
setlocal
set "NoDefaultCurrentDirectoryInExePath=1"
set "APPPY=%USERPROFILE%\.changeview\app\Scripts\python.exe"
if exist "%APPPY%" goto open
echo Run "Setup ChangeView" first.
goto end

:open
"%APPPY%" -P -m changeview browser %*

:end
echo.
if not defined CHANGEVIEW_NO_PAUSE pause
