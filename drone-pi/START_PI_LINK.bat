@echo off
rem The drone Pi's link for the VARUNA GCS app (port 8000):
rem same network first, Tailscale (varuna-drone) second. Close this window to stop it.
title VARUNA drone Pi link
cd /d "%~dp0"
py -3 pi_link.py
pause
