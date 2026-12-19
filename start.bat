@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

set "VENV_DIR=%~dp0.venv"
set "PY=%VENV_DIR%\Scripts\python.exe"
set "REQ=%~dp0requirements.txt"
set "REQ_STAMP=%VENV_DIR%\.req_installed"
set "NEED_INSTALL=0"

if not exist "%PY%" (
    echo [Audio Studio] Local .venv not found. Creating virtual environment...
    set "BASE_PY="
    where py >nul 2>&1 && (
        py -3 -c "import sys" >nul 2>&1 && set "BASE_PY=py -3"
    )
    if not defined BASE_PY (
        where python >nul 2>&1 && (
            python -c "import sys" >nul 2>&1 && set "BASE_PY=python"
        )
    )
    if not defined BASE_PY (
        echo [ERROR] Python 3 not found in PATH. Please install Python 3.10+.
        pause
        exit /b 1
    )

    echo [Audio Studio] Creating .venv using !BASE_PY!...
    !BASE_PY! -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create .venv.
        pause
        exit /b 1
    )
    set "NEED_INSTALL=1"
) else if not exist "%REQ_STAMP%" (
    set "NEED_INSTALL=1"
) else if exist "%REQ%" (
    fc /b "%REQ%" "%REQ_STAMP%" >nul 2>&1
    if errorlevel 1 set "NEED_INSTALL=1"
)

if "%NEED_INSTALL%"=="1" if exist "%REQ%" (
    echo [Audio Studio] Installing/syncing dependencies from requirements.txt...
    "%PY%" -m pip install --upgrade pip
    "%PY%" -m pip install -r "%REQ%"
    if errorlevel 1 (
        echo [ERROR] pip install failed. Check network or requirements.txt.
        pause
        exit /b 1
    )
    copy /y "%REQ%" "%REQ_STAMP%" >nul
)

"%PY%" run.py %*
pause
endlocal
