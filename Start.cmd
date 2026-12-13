@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "arg=--open"
if /I "%~1"=="--check" set "arg=--check"
if exist "..\runtime\python\python.exe" (
  "..\runtime\python\python.exe" -B -X utf8 replay.py %arg%
  goto result
)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B -X utf8 replay.py %arg%
  goto result
)
py -3 -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -B -X utf8 replay.py %arg%
  goto result
)
python -c "import sys; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -B -X utf8 replay.py %arg%
  goto result
)
echo Python 3.10+ not found. The offline report works without installing anything:
echo demo-report\index.html
echo Python for Windows: https://www.python.org/downloads/windows/
set "code=2"
goto done
:result
set "code=%errorlevel%"
:done
popd
if /I not "%~1"=="--check" pause
exit /b %code%
