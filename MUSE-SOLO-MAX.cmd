@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "MODE=max"
if not "%~3"=="" goto usage
if "%~1"=="" goto run
if /i "%~1"=="--check" goto check
if /i "%~1"=="max" goto run
if /i "%~1"=="long" goto long
if /i "%~1"=="stock" goto stock
goto usage
:long
set "MODE=long"
goto run
:stock
set "MODE=stock"
:run
if /i "%~2"=="--check" goto check
if not "%~2"=="" goto usage
"%PY%" -B "%~dp0tools\start_smax.py" %MODE%
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not "%RC%"=="130" pause
exit /b %RC%
:check
"%PY%" -B "%~dp0tools\start_smax.py" %MODE% --check
exit /b %ERRORLEVEL%
:usage
echo Usage: MUSE-SOLO-MAX.cmd [max^|long^|stock] [--check]
exit /b 2
