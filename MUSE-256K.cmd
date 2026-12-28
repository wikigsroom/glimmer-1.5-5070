@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "MODE=auto"
if "%~1"=="" goto startmode
if /i "%~1"=="auto" goto startmode
if "%~1"=="4" goto normal
if /i "%~1"=="safe" goto safe
if /i "%~1"=="fast" goto fast
if "%~1"=="8" goto eight
if /i "%~1"=="--check" goto check
goto usage
:normal
set "MODE=4"
goto startmode
:safe
set "MODE=safe"
goto startmode
:fast
set "MODE=fast"
goto startmode
:eight
set "MODE=8"
:startmode
if /i "%~2"=="--check" goto check
if not "%~2"=="" goto usage
"%PY%" -B "%~dp0tools\serve256.py" %MODE%
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not "%RC%"=="130" pause
exit /b %RC%
:check
"%PY%" -B "%~dp0tools\serve256.py" %MODE% --check
exit /b %ERRORLEVEL%
:usage
echo Usage: MUSE-256K.cmd [auto^|4^|safe^|fast^|8] [--check]
exit /b 2
