@echo off
rem VARUNA - set every boat parameter on the Pixhawk in one go.
rem
rem   1. Plug the Pixhawk into THIS laptop with its USB cable (no phone in between).
rem   2. Double-click this file. It waits up to 2 minutes for the Pixhawk.
rem   3. It saves a backup of the old parameters, writes the VARUNA boat settings,
rem      reads every one back, restarts the Pixhawk and prints the pre-arm report.
rem
rem It refuses to write while the boat is ARMED. Your calibrations (accel, compass,
rem radio) are never touched. Backups + reports: boat-hub\pixhawk\
rem
rem   SETUP_PIXHAWK.bat --mav tcp:varuna-boat:5760   (through the boat phone instead of USB)
rem   SETUP_PIXHAWK.bat --check                       (only look, write nothing)
setlocal
cd /d "%~dp0"
title VARUNA - Pixhawk setup
if /i "%~1"=="--check" (
  py boat-hub\pixhawk_setup.py --wait 2
) else (
  py boat-hub\pixhawk_setup.py --apply --wait 2 %*
)
echo.
echo Finished. The full report is in boat-hub\pixhawk\ (newest setup_report_*.txt).
pause
