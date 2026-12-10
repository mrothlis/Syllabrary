@echo off
rem Run a Syllabrary management command, for example:
rem   C:\Syllabrary\deploy\windows\manage.cmd createsuperuser
cd /d "%~dp0..\.."
"venv\Scripts\python.exe" manage.py %*
