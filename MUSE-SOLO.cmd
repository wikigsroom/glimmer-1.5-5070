@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "MODE=solo"
if "%~1"=="" goto run
if /i "%~1"=="solo" goto run
if /i "%~1"=="--check" goto check
if /i "%~1"=="long" goto long
if /i "%~1"=="short32" goto short
echo MUSE-SOLO.cmd [solo^|long^|short32] [--check]
exit /b 2
:long
set "MODE=long"
goto run
:short
set "MODE=short32"
:run
if /i "%~2"=="--check" goto check
if not "%~2"=="" exit /b 2
"%PY%" -B "%~dp0tools\serve_solo.py" %MODE%
exit /b %ERRORLEVEL%
:check
"%PY%" -B "%~dp0tools\serve_solo.py" %MODE% --check
exit /b %ERRORLEVEL%
