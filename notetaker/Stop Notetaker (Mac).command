#!/bin/bash
# Double-click to stop Notetaker. Your notes are kept.
cd "$(dirname "$0")" || exit 1
docker compose stop && echo "Notetaker stopped. Your notes are safe."
read -r -p "Press Enter to close." _
