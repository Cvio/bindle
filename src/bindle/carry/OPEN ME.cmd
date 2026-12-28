@echo off
title Bindle
setlocal
set PYTHONNOUSERSITE=1
set PYTHONDONTWRITEBYTECODE=1
set PYTHONHOME=
set PYTHONPATH=
set FIT=yes
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set FIT=no
if /i "%PROCESSOR_ARCHITEW6432%"=="ARM64" set FIT=no
if /i "%PROCESSOR_ARCHITECTURE%"=="x86" if not defined PROCESSOR_ARCHITEW6432 set FIT=no
if "%FIT%"=="no" (
  echo.
  echo This bindle doesn't fit this PC.
  echo   Why:  its programs are made for Windows with a usual processor, named x64.
  echo   Next: use a PC with an Intel or AMD processor, and Windows with 64 bit.
  echo.
  if not defined BINDLE_NO_PAUSE pause
  exit /b 1
)
if not exist "%~dp0tools\python\python.exe" (
  echo.
  echo This bindle isn't complete. A part of it is missing.
  echo   Why:  not everything was copied, or the packing was stopped.
  echo   Next: copy the whole folder again, or pack it again.
  echo.
  if not defined BINDLE_NO_PAUSE pause
  exit /b 1
)
rem Windows reads all of this block at once. So the end works, even if the drive is gone.
(
  "%~dp0tools\python\python.exe" -X utf8 -E -s "%~dp0tools\open_bindle.py" %* && (
    echo.
    if not defined BINDLE_NO_PAUSE pause
    exit /b 0
  )
  if errorlevel 3 if not errorlevel 4 (
    echo.
    if not defined BINDLE_NO_PAUSE pause
    exit /b 1
  )
  echo.
  echo Something stopped the program that opens the bindle.
  echo   Why:  the drive was pulled out, or a file on it is broken.
  echo   Next: plug it in, and try again. If it stays, pack it again on another drive.
  echo.
  if not defined BINDLE_NO_PAUSE pause
  exit /b 1
)
