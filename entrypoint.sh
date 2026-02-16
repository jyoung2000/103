#!/bin/bash
set -e

# Default to Unraid's nobody:users (99:100)
PUID=${PUID:-99}
PGID=${PGID:-100}

echo "Starting with UID=$PUID, GID=$PGID"

# Adjust the scraper group and user to match requested PUID/PGID
groupmod -o -g "$PGID" scraper 2>/dev/null || true
usermod -o -u "$PUID" -g "$PGID" scraper 2>/dev/null || true

# Create /app/data subdirectories
# Volume mount overwrites anything Dockerfile created, so we MUST do this here
mkdir -p /app/data/logs /app/data/config /app/data/temp /app/data/wallpapers

# Fix ownership — /app/data is INSIDE the app dir so chown works
# (Unlike /data which is a top-level mount point where chown fails on Unraid)
chown -R scraper:scraper /app/data
chown -R scraper:scraper /app/src 2>/dev/null || true
chown -R scraper:scraper /opt/playwright-browsers 2>/dev/null || true

# Copy huggingface model cache from root to scraper user's home
if [ -d /root/.cache/huggingface ] && [ ! -d /home/scraper/.cache/huggingface ]; then
    mkdir -p /home/scraper/.cache
    cp -r /root/.cache/huggingface /home/scraper/.cache/huggingface
    chown -R scraper:scraper /home/scraper/.cache
    echo "Model cache copied to scraper user"
fi

echo "Permissions fixed. Dropping to user scraper (UID=$PUID, GID=$PGID)..."

# Drop privileges and exec the CMD (uvicorn)
exec gosu scraper "$@"
