#!/usr/bin/env bash
# Starts the TV control panel (webui/panel.py) on the TV's desktop. Run by the tv-panel user
# service (scripts/phase1/95-tv-panel.sh). Waits for the desktop if it isn't up yet.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
for _ in $(seq 1 120); do
  WL="$(find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-[0-9]' -printf '%f\n' 2>/dev/null | sort | head -1)"
  [ -n "$WL" ] && break
  sleep 5
done
if [ -z "${WL:-}" ]; then
  echo "TV panel: the desktop (Wayland) isn't running; trying again later" >&2
  exit 1
fi
export WAYLAND_DISPLAY="$WL" GDK_BACKEND=wayland
exec /usr/bin/python3 -I "$HERE/panel.py"
