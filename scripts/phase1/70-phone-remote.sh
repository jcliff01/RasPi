#!/usr/bin/env bash
# 1.14 Phone remote: lets the TV Hub (1.13) press keys, move the mouse and type on the TV.
# Installs small tools from Raspberry Pi OS's own apt repo:
#   wtype     types keys and text   (Wayland virtual keyboard; labwc supports it)
#   wlrctl    moves and clicks the mouse   (Wayland virtual pointer; labwc supports it)
#   playerctl play/pause/next for YouTube, YouTube Music and Spotify in the browser
#   wlr-randr sofa mode: makes everything on the TV bigger (usually already installed)
# If the desktop was switched to X11 (1.12), it installs xdotool instead of wtype/wlrctl.
# Safe to re-run. Needs the TV Hub service from 60-tv-hub.sh and the desktop logged in on the TV.
source "$(dirname "$0")/../lib.sh"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PORT=8080
RUNTIME="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

step "Pre-checks"
WL="$(find "$RUNTIME" -maxdepth 1 -type s -name 'wayland-[0-9]' -printf '%f\n' 2>/dev/null | sort | head -1)"
if [ -n "$WL" ]; then
  SESSION=wayland; TOOLS=(wtype wlrctl playerctl wlr-randr)
elif [ -S /tmp/.X11-unix/X0 ]; then
  SESSION=x11; TOOLS=(xdotool playerctl)
else
  die "The desktop isn't running on the TV. Ask Jake to turn the TV on and check the Pi shows its desktop, then re-run."
fi
echo "Desktop session: $SESSION${WL:+ ($WL)}"
systemctl --user is-active --quiet tv-hub.service || die "TV Hub isn't running. Do step 1.13 first: bash scripts/phase1/60-tv-hub.sh"

step "Install ${TOOLS[*]}"
MISSING=()
for t in "${TOOLS[@]}"; do dpkg -s "$t" >/dev/null 2>&1 || MISSING+=("$t"); done
if [ "${#MISSING[@]}" -gt 0 ]; then
  need_sudo
  need_internet
  need_free_gb 3
  apt_install "${MISSING[@]}"
else
  echo "Already installed."
fi

step "Restart TV Hub with the new code"
bash "$REPO/scripts/phase1/60-tv-hub.sh" >/dev/null || die "60-tv-hub.sh failed: see $LOG"

step "Verify"
export XDG_RUNTIME_DIR="$RUNTIME"
if [ "$SESSION" = wayland ]; then
  export WAYLAND_DISPLAY="$WL"
  # Harmless test presses: Shift on its own, and nudge the mouse 1 pixel right and back.
  python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import vkbd; vkbd.VirtualKeyboard(sys.argv[2], sys.argv[3]).press("Shift_L")' \
      "$REPO/webui" "$RUNTIME" "$WL" \
    || die "The desktop refused the virtual keyboard (webui/vkbd.py). See docs/phase-1-media-station.md 1.14."
  wlrctl pointer move 1 0 && wlrctl pointer move -1 0 \
    || die "The desktop refused the virtual mouse (wlrctl). See docs/phase-1-media-station.md 1.14."
  wlr-randr | grep -q "Scale:" || die "wlr-randr can't see the TV screen, so sofa mode won't work."
else
  export DISPLAY=:0
  xdotool key Shift_L && xdotool mousemove_relative -- 1 0 && xdotool mousemove_relative -- -1 0 \
    || die "xdotool couldn't reach the X11 desktop."
fi
playerctl --version >/dev/null || die "playerctl doesn't run"
curl -fsS --max-time 5 "http://127.0.0.1:$PORT/api/status" \
  | python3 -I -c 'import json, sys; i = json.load(sys.stdin)["input"]; sys.exit(0 if i["available"] else 1)' \
  || die "TV Hub doesn't see the remote tools: journalctl --user -u tv-hub -n 30"
IP="$(hostname -I | awk '{print $1}')"
ok "Phone remote ready. On a phone on the home Wi-Fi: http://$IP:$PORT  PIN: $(cat "$HOME/.config/tv-hub/pin")"
