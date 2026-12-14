@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto run

echo [AfriCast] First run: creating a Python 3.12/3.13 environment...

python -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3,12),(3,13)) else 1)" >nul 2>nul
if not errorlevel 1 goto setup_python

py -3.13 -c "import sys" >nul 2>nul
if not errorlevel 1 goto setup_py313

py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 goto setup_py312

echo [AfriCast] Python 3.12 or 3.13 was not found.
goto failed

:setup_python
python scripts\setup_environment.py
goto setup_done

:setup_py313
py -3.13 scripts\setup_environment.py
goto setup_done

:setup_py312
py -3.12 scripts\setup_environment.py

:setup_done
if errorlevel 1 goto failed

:run
echo [AfriCast] Starting the workspace...
".venv\Scripts\python.exe" launch.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo [AfriCast] Startup failed; see the message above.
pause
exit /b 1
