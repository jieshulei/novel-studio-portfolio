@echo off
setlocal
cd /d "%~dp0"
echo Generate a new sample chapter with Codex using brief.md and the demo book.
echo Sends these inputs to the model and uses your account quota.
choice /C YN /M "Run the writing workflow now"
if errorlevel 2 exit /b
if not errorlevel 1 exit /b
for /f %%i in ('python -c "import uuid;print(uuid.uuid4().hex)"') do set "studio_job=work\sample-%%i"
if not defined studio_job exit /b 1
echo %studio_job%
python -B -X utf8 compose.py "%studio_job%" --preview
if errorlevel 1 (
  echo No candidate delivered. Inspect the job directory.
  pause
  exit /b 1
)
start "" "%studio_job%\reading.html"
