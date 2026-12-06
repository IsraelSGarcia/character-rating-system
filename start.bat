@echo off
cd /d "%~dp0"

:: 1. Check if server is already running on port 5050
netstat -ano 2>nul | findstr /R /C:":5050 .*LISTENING" >nul 2>&1
if %ERRORLEVEL% equ 0 (
    start http://127.0.0.1:5050
    exit
)

:: 2. Locate pythonw (windowless background Python runner)
set "PY_BIN=pythonw"
where pythonw >nul 2>&1
if %ERRORLEVEL% neq 0 (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        if exist "%%~dpIpythonw.exe" set "PY_BIN=%%~dpIpythonw.exe"
    )
)

:: 3. Launch server detached in background; run.py automatically opens the browser
start "" "%PY_BIN%" run.py --port 5050 %*
exit
