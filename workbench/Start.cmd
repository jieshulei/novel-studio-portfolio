@echo off
cd /d "%~dp0"
title Novel Studio - Close this window to stop
python -B -X utf8 studio.py
if errorlevel 1 (
  echo Starting the offline edition...
  start "" "index.html"
  pause
)
