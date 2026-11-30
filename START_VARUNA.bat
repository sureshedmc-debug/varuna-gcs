@echo off
rem VARUNA - ONE double-click starts everything:
rem   1. Boat hub    boat-hub\start_boat_hub.bat               -> port 8001 (Pixhawk + phone GPS/video via the boat phone)
rem   2. Drone       drone-pi\phone-link\start_laptop_backend.bat -> port 8000 (VARUNA Cam phone)
rem   3. The VARUNA GCS desktop app
rem
rem The boat and drone run in their own (minimised) windows - close a window to stop
rem that part. A part that is already running is left alone.
rem
rem   START_VARUNA.bat          everything
rem   START_VARUNA.bat boat     boat + app
rem   START_VARUNA.bat drone    drone + app
setlocal
cd /d "%~dp0"
set "WHAT=%~1"
if "%WHAT%"=="" set "WHAT=all"
title VARUNA - starting

echo ============================================
echo   VARUNA - starting %WHAT%
echo ============================================
echo  Boat phone : VARUNA Boat Link 4.0 open, Pixhawk on its USB, Tailscale on (name varuna-boat)
echo  Boat       : powered, FS-i6 on (CH6 UP = your sticks / MANUAL, DOWN = laptop or mission)
echo  Drone      : Pi on (same Wi-Fi as this laptop, or Tailscale name varuna-drone) - or the VARUNA Cam phone
echo.

if /i "%WHAT%"=="drone" goto drone

rem ---- 1. boat hub
netstat -ano | findstr /r /c:":8001 .*LISTENING" >nul
if not errorlevel 1 (
  echo [boat]  already running on port 8001
) else (
  echo [boat]  starting...
  start "VARUNA boat" /min /d "%~dp0boat-hub" cmd /k start_boat_hub.bat
)
if /i "%WHAT%"=="boat" goto app

:drone
rem ---- 2. drone: the Pi when it answers (same network first, Tailscale second),
rem         else the laptop backend for the VARUNA Cam phone
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo [drone] already running on port 8000
  goto droneok
)
echo [drone] looking for the drone Pi...
py -3 "%~dp0drone-pi\pi_link.py" --check
if not errorlevel 1 (
  echo [drone] Pi found: starting the app link
  start "VARUNA drone" /min /d "%~dp0drone-pi" cmd /k py -3 pi_link.py
) else (
  echo [drone] no Pi: starting the phone backend
  start "VARUNA drone" /min /d "%~dp0drone-pi\phone-link" cmd /k start_laptop_backend.bat
)
:droneok

:app
rem ---- 3. the desktop app
tasklist /fi "imagename eq VARUNA GCS.exe" | find /i "VARUNA GCS.exe" >nul
if not errorlevel 1 (
  echo [app]   already open
  goto done
)
set "APP=%ProgramFiles%\VARUNA GCS\VARUNA GCS.exe"
if not exist "%APP%" set "APP=%LOCALAPPDATA%\Programs\VARUNA GCS\VARUNA GCS.exe"
if not exist "%APP%" (
  echo [app]   VARUNA GCS is not installed - run "Update VARUNA GCS" on the desktop once.
  goto done
)
rem give the hub a moment so the app finds the boat at once
timeout /t 3 /nobreak >nul
echo [app]   opening VARUNA GCS...
start "" "%APP%"

:done
echo.
echo Done. Boat = port 8001, drone = port 8000. To stop: close the "VARUNA boat" / "VARUNA drone" windows.
timeout /t 6 >nul

