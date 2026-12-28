@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "MODE=perf"
if not "%~3"=="" goto usage
if "%~1"=="" goto action
if /i "%~1"=="--check" goto check
if /i "%~1"=="--smoke" goto smoke
if /i "%~1"=="perf" goto action
if /i "%~1"=="reason" goto reason
if /i "%~1"=="repeat" goto repeat
if /i "%~1"=="gpu" goto gpu
goto usage
:reason
set "MODE=reason"
goto action
:repeat
set "MODE=repeat"
goto action
:gpu
set "MODE=gpu"
:action
if /i "%~2"=="--check" goto check
if /i "%~2"=="--smoke" goto smoke
if not "%~2"=="" goto usage
"%PY%" -B "%~dp0tools\serve_perf256.py" %MODE%
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" if not "%RC%"=="130" pause
exit /b %RC%
:check
"%PY%" -B "%~dp0tools\serve_perf256.py" %MODE% --check
exit /b %ERRORLEVEL%
:smoke
"%PY%" -B "%~dp0tools\serve_perf256.py" %MODE% --smoke
exit /b %ERRORLEVEL%
:usage
echo Usage: MUSE-256K-PERF.cmd [perf^|repeat^|reason^|gpu] [--check^|--smoke]
exit /b 2
