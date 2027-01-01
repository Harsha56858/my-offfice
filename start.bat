@echo off
cd /d "%~dp0"
echo Starting the agent team. Keep this window open while you use it.
python -m pip install -q -r requirements.txt || (pause & exit /b 1)
set OPEN_BROWSER=1
python app.py
pause
