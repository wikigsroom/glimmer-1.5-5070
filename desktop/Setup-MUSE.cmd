@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
".\MUSE Desktop\python\python.exe" -B -X utf8 -u ".\MUSE Desktop\setup_muse.py"
set "result=%errorlevel%"
popd
if not "%result%"=="0" echo Setup did not complete. See the message above.
pause
exit /b %result%
