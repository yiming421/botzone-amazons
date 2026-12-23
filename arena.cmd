@echo off
setlocal
wsl.exe --distribution Ubuntu --cd "%~dp0." --exec /usr/bin/python3 -I -B arena.py %*
exit /b %errorlevel%
