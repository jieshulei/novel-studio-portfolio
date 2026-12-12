@echo off
cd /d "%~dp0"
title Novel Studio - local review - Ctrl+C to stop
python -B -X utf8 launch_review.py
if errorlevel 1 pause
