#!/usr/bin/env bash
# Starts (or restarts) the virtual sound card that the meeting bots play into.
pulseaudio --kill >/dev/null 2>&1 || true
pkill -x pulseaudio >/dev/null 2>&1 || true
rm -rf /tmp/pulse-* /root/.config/pulse /run/pulse /var/run/pulse /root/.pulse* 2>/dev/null || true
pulseaudio --daemonize=yes --exit-idle-time=-1 --disallow-exit=yes --log-target=stderr >/tmp/pulse.log 2>&1 || true
for i in $(seq 1 30); do pactl info >/dev/null 2>&1 && break; sleep 0.5; done
pactl load-module module-null-sink sink_name=nt_default sink_properties=device.description=nt_default >/dev/null 2>&1 || true
pactl set-default-sink nt_default >/dev/null 2>&1 || true
pactl info >/dev/null 2>&1
