@echo off
setlocal
cd /d "%~dp0"
title QQPoker - Public HTTPS
".venv\Scripts\python.exe" -X utf8 share.py --configure
pause
