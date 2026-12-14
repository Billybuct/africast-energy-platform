@echo off
setlocal
cd /d "%~dp0"

python -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3,12),(3,13)) else 1)" >nul 2>nul
if not errorlevel 1 goto setup_python

py -3.13 -c "import sys" >nul 2>nul
if not errorlevel 1 goto setup_py313

py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 goto setup_py312

echo Setup failed. Python 3.12 or 3.13 is required.
pause
exit /b 1

:setup_python
python scripts\setup_environment.py
goto done

:setup_py313
py -3.13 scripts\setup_environment.py
goto done

:setup_py312
py -3.12 scripts\setup_environment.py

:done
if errorlevel 1 echo Setup failed. Read the messages above.
pause
