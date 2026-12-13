@echo off
rem Double-click to start Notetaker on Windows. Running it again also installs updates.
cd /d "%~dp0"
where docker >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop is not installed. Get it from https://www.docker.com/products/docker-desktop/ and try again.
  pause
  exit /b 1
)
docker info >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop is not running. Open Docker Desktop, wait until it says it is running, then try again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env >nul
echo Starting Notetaker. The first time takes 5-10 minutes...
docker compose up -d --build
if errorlevel 1 (
  echo Something went wrong. Copy the messages above and share them for help.
  pause
  exit /b 1
)
timeout /t 3 >nul
start "" http://localhost:8080
echo Notetaker is running at http://localhost:8080 - you can close this window.
pause
