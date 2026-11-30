@echo off
rem VARUNA boat hub - the boat link on THIS laptop, port 8001.
rem
rem   Pixhawk --USB OTG-- boat phone (VARUNA Boat Link 4.0: phone GPS + video + MAVLink on 5760)
rem          --Tailscale (name varuna-boat)--  this hub  --  the VARUNA GCS app
rem
rem   Pool    : the app's captain drives (Pixhawk MANUAL + stick overrides on CH1/CH3/CH5).
rem   Outdoors: Mission tab > Boat - the Pixhawk drives the waypoints itself (AUTO).
rem The FS-i6 always wins: CH6 switch UP = MANUAL, your sticks. Only the transmitter can arm.
rem To pin the phone address:  start_boat_hub.bat --phone http://100.x.x.x:8080
setlocal
title VARUNA boat hub (keep this window open)
cd /d "%~dp0"
echo VARUNA boat hub - keep this window open while using the boat.
echo  - Tailscale connected here and on the boat phone (name varuna-boat)
echo  - VARUNA Boat Link 4.0 open on the boat phone, Pixhawk on its USB (OTG)
echo  - boat powered, FS-i6 on
echo  (close this window to stop)
echo.
:again
py boat_hub.py --port 8001 %*
echo.
echo The boat hub stopped - starting it again in 3 seconds (close this window to stop).
timeout /t 3 >nul
goto again
