# Notetaker: a meeting bot that joins Google Meet / Microsoft Teams,
# records the call audio, transcribes it on this computer and writes minutes.
#
# The Playwright image already contains Chromium and everything it needs,
# for both Intel/AMD (Windows) and Apple Silicon (Mac) computers.
FROM mcr.microsoft.com/playwright/python:v1.55.0-noble

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/data/models \
    DISPLAY=:99 \
    TZ=UTC

# Virtual screen (Xvfb), virtual sound card (PulseAudio) and audio recorder (ffmpeg)
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      xvfb pulseaudio pulseaudio-utils ffmpeg fonts-noto-color-emoji fonts-dejavu-core tini \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/notetaker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Silent "microphone" and plain "camera" for the bot, so it can never make noise in a call.
RUN mkdir -p /opt/notetaker/media \
 && ffmpeg -loglevel error -f lavfi -i anullsrc=r=48000:cl=mono -t 10 /opt/notetaker/media/silence.wav \
 && ffmpeg -loglevel error -f lavfi -i color=c=0x1f2937:s=640x360:r=5 -t 2 -pix_fmt yuv420p /opt/notetaker/media/blank.y4m

COPY docker/entrypoint.sh docker/start-audio.sh /usr/local/bin/
COPY app ./app
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/start-audio.sh

VOLUME ["/data"]
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
