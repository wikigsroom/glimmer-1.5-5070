@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "N=4"
if "%~1"=="" goto run
if "%~1"=="1" goto one
if "%~1"=="4" goto run
if "%~1"=="8" goto eight
echo Usage: MUSE-128K.cmd [1^|4^|8] [--check]
exit /b 2
:one
set "N=1"
goto run
:eight
set "N=8"
:run
if "%~2"=="--check" goto check
if not "%~2"=="" exit /b 2
"%PY%" -B "%~dp0tools\serve128.py" %N%
exit /b %ERRORLEVEL%
:check
"%PY%" -B "%~dp0tools\serve128.py" %N% --check
exit /b %ERRORLEVEL%
