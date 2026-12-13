#!/usr/bin/env bash
# Starts the virtual screen and sound card, then the Notetaker web app.
set -e
mkdir -p /data/meetings /data/models

rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 1280x720x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &

# PulseAudio: one always-present default sink; each bot gets its own sink at join time.
pulseaudio --daemonize=yes --exit-idle-time=-1 --disallow-exit=yes --log-target=stderr >/tmp/pulse.log 2>&1 || true
for i in $(seq 1 20); do pactl info >/dev/null 2>&1 && break; sleep 0.5; done
pactl load-module module-null-sink sink_name=nt_default sink_properties=device.description=nt_default >/dev/null 2>&1 || true
pactl set-default-sink nt_default >/dev/null 2>&1 || true

exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --log-level warning
