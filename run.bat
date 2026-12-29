@echo off
setlocal enabledelayedexpansion

title Character Preference Rating System

:: Ensure execution from the repository directory
cd /d "%~dp0"

:: Check Python availability
where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python was not found in your PATH.
    echo Please install Python 3.10 or newer and check "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

:: If first argument is "test", run the test suite
if /i "%~1"=="test" (
    echo Running test suite...
    python -m pytest -v
    exit /b %ERRORLEVEL%
)

:: If first argument is a known CLI command, forward to character_rating.cli
set "IS_CLI=0"
for %%C in (import-collection import-mal-xml admit export-collection export-archive restore-archive rankings diagnostics compare recalculate) do (
    if /i "%~1"=="%%C" set "IS_CLI=1"
)
if /i "%~1"=="cli" (
    set "IS_CLI=1"
    set "ARGS=%*"
    set "ARGS=!ARGS:*cli =!"
    python -m character_rating.cli !ARGS!
    exit /b %ERRORLEVEL%
)

if "!IS_CLI!"=="1" (
    python -m character_rating.cli %*
    exit /b %ERRORLEVEL%
)

:: If user explicitly asks for console / foreground logs
if /i "%~1"=="--console" (
    python run.py --no-browser
    exit /b %ERRORLEVEL%
)
if /i "%~1"=="--foreground" (
    python run.py --no-browser
    exit /b %ERRORLEVEL%
)

:: If other custom flags are passed (e.g. --port 8080), forward directly
if not "%~1"=="" (
    python run.py %*
    exit /b %ERRORLEVEL%
)

:: Default (no arguments / double-click):
:: Launch the windowless background server and close the terminal window immediately
call "%~dp0start.bat"
exit
