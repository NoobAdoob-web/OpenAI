#!/usr/bin/env bash
# Starts the virtual screen and sound card, then the Notetaker web app.
set -e
mkdir -p /data/meetings /data/models

rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1280x720x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &

# PulseAudio (virtual sound card). Clear leftovers from a previous run first, otherwise it
# refuses to start after the container restarts (e.g. after the laptop reboots).
/usr/local/bin/start-audio.sh || echo "Warning: the virtual sound card did not start; it will be retried at meeting time."

exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --log-level warning
