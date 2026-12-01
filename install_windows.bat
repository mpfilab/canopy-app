@echo off
rem Double-click to install or update the canopy app on Windows. Everything goes into %USERPROFILE%\CanopyApp.
rem This file is plain ASCII with CRLF line ends; the messages in Chinese come from packaging\install_windows.ps1.
setlocal
cd /d "%~dp0"
if not exist "%~dp0packaging\install_windows.ps1" goto notextracted
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0packaging\install_windows.ps1" -OpenFolder
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" goto failed
echo Done. Double-click "Start Canopy" in the folder that just opened.
goto end
:failed
echo The install did not finish. Please copy the text above and send it to the lab.
goto end
:notextracted
echo Please extract the ZIP file first: right-click it, choose Extract All,
echo then double-click install_windows.bat in the extracted folder.
:end
echo.
pause
