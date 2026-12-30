@echo off
setlocal
cd /d "%~dp0"
title QQPoker - Friends
".venv\Scripts\python.exe" -X utf8 share.py
pause
