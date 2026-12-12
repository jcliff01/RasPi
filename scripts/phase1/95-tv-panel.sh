#!/usr/bin/env bash
# 1.17 TV control panel: a small "Menu" tab floating over every app on the TV that drops down
# into a big, movable control panel (play/pause, volume, back, full screen, open/close apps,
# TV home, sofa mode, what's playing, Wi-Fi, time). See webui/panel.py.
# Installs from Raspberry Pi OS's own apt repo (usually already there on the desktop image):
#   python3-gi, gir1.2-gtk-3.0       GTK for Python (the panel's window and buttons)
#   gir1.2-gtklayershell-0.1         lets the panel float above full-screen apps on labwc
# Runs as the user service tv-panel (no sudo needed for that). Safe to re-run; re-run after
# `git pull` to load new code (it also restarts the TV Hub, like 70-phone-remote.sh does).
#   bash scripts/phase1/95-tv-panel.sh            install or update, and start it
#   bash scripts/phase1/95-tv-panel.sh --remove   stop it and take it away (the code stays)
source "$(dirname "$0")/../lib.sh"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
UNIT="$HOME/.config/systemd/user/tv-panel.service"
RUNTIME="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
PKGS=(python3-gi gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1)

if [ "${1:-}" = "--remove" ]; then
  step "Remove the TV control panel"
  systemctl --user disable --now tv-panel.service 2>/dev/null || true
  rm -f "$UNIT"
  systemctl --user daemon-reload
  ok "TV control panel removed (the code stays in $REPO/webui)"
  exit 0
fi
[ -z "${1:-}" ] || die "Unknown option '$1'. Use no option, or --remove."

step "Pre-checks"
WL="$(find "$RUNTIME" -maxdepth 1 -type s -name 'wayland-[0-9]' -printf '%f\n' 2>/dev/null | sort | head -1)"
[ -n "$WL" ] || die "The TV's desktop (Wayland) isn't running. Ask Jake to turn the TV on and check the Pi shows its desktop, then re-run."
systemctl --user is-active --quiet tv-hub.service || die "TV Hub isn't running. Do step 1.13 first: bash scripts/phase1/60-tv-hub.sh"
python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$REPO/webui/panel.py" || die "webui/panel.py has a syntax error"

step "Install ${PKGS[*]}"
MISSING=()
for p in "${PKGS[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
if [ "${#MISSING[@]}" -gt 0 ]; then
  need_sudo
  need_internet
  need_free_gb 3
  apt_install "${MISSING[@]}"
else
  echo "Already installed."
fi
XDG_RUNTIME_DIR="$RUNTIME" WAYLAND_DISPLAY="$WL" python3 -I -c '
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gtk, GtkLayerShell
assert GtkLayerShell.is_supported(), "the desktop does not support layer shell"' \
  || die "GTK layer shell doesn't work on this desktop (see the error above)."

step "Restart TV Hub with the new code"
bash "$REPO/scripts/phase1/60-tv-hub.sh" >/dev/null || die "60-tv-hub.sh failed: see $LOG"

step "Service (starts with the desktop)"
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<UNITEOF
[Unit]
Description=TV control panel: the Menu tab over every app on the TV
Documentation=file://$REPO/docs/phase-1-media-station.md
After=tv-hub.service

[Service]
ExecStart=/usr/bin/bash $REPO/webui/tv-panel.sh
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
UNITEOF
systemctl --user daemon-reload
systemctl --user enable tv-panel.service >/dev/null 2>&1
systemctl --user restart tv-panel.service

step "Verify"
READY=""
for _ in $(seq 1 15); do
  sleep 1
  READY="$(journalctl --user -u tv-panel --since '-30s' --no-pager -o cat 2>/dev/null | grep 'TV panel ready' | tail -1 || true)"
  [ -n "$READY" ] && break
done
systemctl --user is-active --quiet tv-panel.service || die "The panel isn't running: journalctl --user -u tv-panel -n 30"
[ -n "$READY" ] || die "The panel started but didn't say it's ready: journalctl --user -u tv-panel -n 30"
grep -q "layer shell: yes" <<<"$READY" || die "The panel runs but can't float above apps: journalctl --user -u tv-panel -n 30"
ok "TV control panel running: a small 'Menu' tab at the top right of the TV. Click it to open the panel; drag it to move it."
