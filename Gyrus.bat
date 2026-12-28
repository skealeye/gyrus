@echo off
rem Start Gyrus with no folder: last time's sessions come back (or one session here if there are none).
rem If Gyrus is already running, this just brings its window to the front.
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -m gyrus
