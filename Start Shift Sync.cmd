@echo off
cd /d "%~dp0"
if not exist ".local\venv\Scripts\python.exe" (
  python -m venv ".local\venv"
  if errorlevel 1 goto failed
)
if not exist ".local\venv\ready" (
  ".local\venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  type nul > ".local\venv\ready"
)
if not exist ".local\desktop\ShiftSyncDesktop.exe" (
  dotnet publish "Desktop\ShiftSyncDesktop.csproj" -c Release -o ".local\desktop" -p:RestoreSources=https://api.nuget.org/v3/index.json
  if errorlevel 1 goto failed
)
".local\venv\Scripts\python.exe" app.py --desktop
if errorlevel 1 goto failed
exit /b
:failed
pause
exit /b 1

