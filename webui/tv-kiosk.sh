#!/usr/bin/env bash
# Shows the TV Hub home screen full screen on the TV. Started at login (if turned on with
# `60-tv-hub.sh --kiosk`), from the menu ("TV Home"), or by the remote's "Show home screen".
# It uses its own browser profile, so it never mixes with your Brave or Chromium sign-ins.
# Safe to run twice: it won't open a second copy.
set -u
URL="http://localhost:${TVHUB_PORT:-8080}/tv"
PROFILE="$HOME/.config/tv-hub/browser"

if pgrep -u "$(id -u)" -f -- "--user-data-dir=$PROFILE" >/dev/null; then
  exit 0
fi

# At login the hub service may still be starting: wait up to 30 seconds.
for _ in $(seq 1 30); do
  curl -fsS -o /dev/null --max-time 2 "$URL" && break
  sleep 1
done

BROWSER="$(command -v chromium || command -v chromium-browser || command -v brave-browser || true)"
if [ -z "$BROWSER" ]; then
  echo "TV Hub: no Chromium or Brave installed yet" >&2
  exit 1
fi

mkdir -p "$PROFILE"
exec "$BROWSER" --kiosk --user-data-dir="$PROFILE" --no-first-run --noerrdialogs \
  --disable-session-crashed-bubble --disable-infobars --password-store=basic "$URL"
