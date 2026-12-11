@echo off
setlocal
py -3 -c "import tkinter" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0app.py"
  if errorlevel 1 pause
  exit /b
)
python -c "import tkinter" >nul 2>&1
if not errorlevel 1 (
  python "%~dp0app.py"
  if errorlevel 1 pause
  exit /b
)
echo Python 3 with tkinter is required.
pause
