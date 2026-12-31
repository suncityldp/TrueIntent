@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "PY=.tmp\v092\Scripts\python.exe"
if not exist "%PY%" set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Please prepare the local Python environment as described in docs\xhs.md.
  goto failed
)
if not exist "frontend\dist\index.html" (
  echo Please run npm --prefix frontend run build.
  goto failed
)
set "PYTHONUTF8=1"
set "PYTHONPATH=%CD%\backend"
if not exist ".tmp\xhs-preview" mkdir ".tmp\xhs-preview" || goto failed
set "TEMP=%CD%\.tmp\xhs-preview"
set "TMP=%TEMP%"
set "TRUEINTENT_DB=%TEMP%\trial.sqlite3"
if /i "%~1"=="--check" (
  "%PY%" scripts\xhs_preview.py --check
  if errorlevel 1 exit /b 1
  exit /b 0
)
"%PY%" scripts\xhs_preview.py
if not errorlevel 1 exit /b 0
:failed
if /i not "%~1"=="--check" pause
exit /b 1
