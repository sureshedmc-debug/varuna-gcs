@echo off
rem VARUNA drone Pi: switch on low-power mode (less undervoltage on a weak supply).
rem   PI_LOW_POWER.bat           apply + reboot the Pi
rem   PI_LOW_POWER.bat --undo    put it all back + reboot
rem   PI_LOW_POWER.bat --status  just show what is on/off and the voltage flags
rem The Pi asks for its own password (sudo) in this window - type it there.
title VARUNA drone Pi - low power
cd /d "%~dp0"
set "KEY=%USERPROFILE%\.ssh\varuna_key"
set "HOST=varuna-drone"
if exist pi_lan.txt set /p HOST=<pi_lan.txt
echo Pi: %HOST%
scp -i "%KEY%" -o ConnectTimeout=8 pi_low_power.sh pi@%HOST%:/home/pi/pi_low_power.sh
if errorlevel 1 (
  echo Could not reach the Pi at %HOST%. Trying Tailscale name varuna-drone...
  set "HOST=varuna-drone"
  scp -i "%KEY%" -o ConnectTimeout=8 pi_low_power.sh pi@varuna-drone:/home/pi/pi_low_power.sh || goto fail
)
if /i "%~1"=="--status" (
  ssh -i "%KEY%" pi@%HOST% "sed -i 's/\r$//' ~/pi_low_power.sh && bash ~/pi_low_power.sh --status"
) else (
  ssh -t -i "%KEY%" pi@%HOST% "sed -i 's/\r$//' ~/pi_low_power.sh && sudo bash ~/pi_low_power.sh %*"
)
echo.
pause
exit /b 0
:fail
echo The Pi did not answer on the same Wi-Fi or on Tailscale. Is it powered on?
pause
exit /b 1