@echo off
set PYTHONUTF8=1
set WECHATAUTO_RHYTHM=fast
set APP_DIR=%~dp0
for %%I in ("%APP_DIR%..") do set BOT_ROOT=%%~fI
cd /d "%APP_DIR%"
"%BOT_ROOT%\.venv\Scripts\python.exe" "%APP_DIR%agent.py"
