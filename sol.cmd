@echo off
setlocal
set "PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%PY%" (
  "%PY%" -I -B -u "%~dp0sol.py" %*
) else (
  py.exe -3 -I -B -u "%~dp0sol.py" %*
)
exit /b %errorlevel%
