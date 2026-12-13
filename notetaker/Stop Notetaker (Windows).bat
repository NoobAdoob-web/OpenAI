@echo off
rem Double-click to stop Notetaker. Your notes are kept.
cd /d "%~dp0"
docker compose stop
echo Notetaker stopped. Your notes are safe.
pause
