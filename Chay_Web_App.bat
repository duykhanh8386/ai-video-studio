@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "STUDIO_DATA_DIR=%~dp0local_data"
set "TEMP=%STUDIO_DATA_DIR%\tmp"
set "TMP=%STUDIO_DATA_DIR%\tmp"
set "TMPDIR=%STUDIO_DATA_DIR%\tmp"
set "HF_HOME=%STUDIO_DATA_DIR%\hf_cache"
set "PHIM3_HOME=%STUDIO_DATA_DIR%\ph_data"
if not exist "%TEMP%" mkdir "%TEMP%"
echo Dang khoi dong AI Video Studio Web App...
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -u local_server.py --open
) else (
    python -u local_server.py --open
)
pause
