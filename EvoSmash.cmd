@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
python -X utf8 tools\launcher.py
if errorlevel 1 echo See the message above.
pause
endlocal
