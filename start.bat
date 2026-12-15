@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=E:\audio-studio\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=E:\chat-studio\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=E:\novel-studio\.venv\Scripts\python.exe"
"%PY%" run.py %*
pause
endlocal
