@echo off
setlocal
cd /d "%~dp0"
echo QBK Paper Terminal - NO REAL FUNDS
echo Open http://127.0.0.1:8000/ in your browser after server starts.
echo Press Ctrl+C to stop.
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" qbk\dashboard.py --port 8000
) else (
  py -3.12 qbk\dashboard.py --port 8000
)
if errorlevel 1 (
  echo Check Python 3.12 installation and port 8000.
  pause
  exit /b 1
)
