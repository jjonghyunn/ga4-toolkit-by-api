@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Pick a Python 3.10+ ("python" first, then the "py" launcher)
set "PY="
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  echo [ERROR] Python 3.10+ not found. https://www.python.org/downloads/
  pause
  exit /b 1
)
%PY% run_web.py
pause
