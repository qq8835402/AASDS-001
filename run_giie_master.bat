@echo off
setlocal
cd /d "%~dp0"

python scripts\giie_master_runner.py --root .
if errorlevel 1 (
    echo ERROR: failed to run the GIIE master pipeline
    exit /b %ERRORLEVEL%
)

echo Master pipeline complete
exit /b 0
