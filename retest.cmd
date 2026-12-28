@echo off
setlocal
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PY=python.exe"
if defined MUSE_PYTHON set "PY=%MUSE_PYTHON%"
set "VARIANT=Fit"
if /I "%~1"=="MaxQ" set "VARIANT=MaxQ"
if not "%~1"=="" if /I not "%~1"=="Fit" if /I not "%~1"=="MaxQ" (
  echo Usage: retest.cmd [Fit^|MaxQ]
  exit /b 2
)
"%PY%" -B -u tools\benchmark.py %VARIANT% --label retest --slots 32 --ctx 24576 --levels 1 2 4 8 16 24 32 --tokens 512 --repeats 2 --ubatch 256 --min-tps 6 --timeout 240 --load-mode none
exit /b %ERRORLEVEL%
