#!/bin/bash
# Double-click to start Notetaker on a Mac. Running it again also installs updates.
cd "$(dirname "$0")" || exit 1
if ! command -v docker >/dev/null 2>&1; then
  echo "Docker Desktop isn't installed. Get it from https://www.docker.com/products/docker-desktop/ and try again."
  read -r -p "Press Enter to close." _; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker Desktop isn't running. Open Docker Desktop, wait until it says it's running, then try again."
  read -r -p "Press Enter to close." _; exit 1
fi
[ -f .env ] || cp .env.example .env
echo "Starting Notetaker. The first time takes 5-10 minutes..."
if docker compose up -d --build; then
  sleep 3
  open "http://localhost:8080"
  echo "Notetaker is running at http://localhost:8080 - you can close this window."
else
  echo "Something went wrong. Copy the messages above and share them for help."
fi
read -r -p "Press Enter to close." _
