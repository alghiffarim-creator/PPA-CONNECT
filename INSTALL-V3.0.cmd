@echo off
setlocal
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Python virtual environment .venv not found. Use the existing PPA-CONNECT folder.
  pause
  exit /b 1
)
echo Installing PPA CONNECT V3.0 backend dependencies...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip check
if errorlevel 1 goto failed
.venv\Scripts\python.exe -c "import pywebpush, cryptography, boto3, psycopg; from importlib.metadata import version; print('WEB PUSH READY: pywebpush '+version('pywebpush'))"
if errorlevel 1 goto failed
echo SUCCESS. Restart the backend in VS Code, then use Settings - Periksa ulang.
pause
exit /b 0
:failed
echo ERROR. Read the error above. No database or certificates were deleted.
pause
exit /b 1
