@echo off
setlocal
chcp 65001 >nul
title NIFTY V11.4 PRIVATE
cd /d "%~dp0"

echo.
echo ==========================================================
echo             NIFTY V11.4 PRIVATE START
echo ==========================================================
echo.
echo Beim ersten Start legst du ein privates Passwort fest.
echo Es gibt keinen Benutzernamen und keine Registrierung.
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python Launcher wurde nicht gefunden.
  goto error
)

py -3.12 --version >nul 2>nul
if errorlevel 1 (
  echo Python 3.12 wurde nicht gefunden.
  echo Fuehre zuerst aus: py install 3.12
  goto error
)

py -3.12 standalone_server.py
if errorlevel 1 goto error
goto end

:error
echo.
echo NIFTY konnte nicht gestartet werden.
echo Bitte sende einen Screenshot der Meldung oberhalb.
pause

:end
endlocal
