#!/usr/bin/env bash
# 1.13 TV Hub: a home screen for the TV and a remote for phones/PCs at http://<pi>:8080
# Installs a user service (no sudo needed). Safe to re-run; re-run after `git pull` to load new code.
#   bash scripts/phase1/60-tv-hub.sh             install or update the service and the "TV Home" menu item
#   bash scripts/phase1/60-tv-hub.sh --kiosk     also show the home screen on the TV at every login
#   bash scripts/phase1/60-tv-hub.sh --no-kiosk  stop showing it at login
#   bash scripts/phase1/60-tv-hub.sh --remove    stop and remove the service, menu item and login item
#   bash scripts/phase1/60-tv-hub.sh --pin       show today's PIN for pairing a new phone (also on the TV home screen;
#                                                it changes every day at 4 AM, phones already paired stay paired)
#   bash scripts/phase1/60-tv-hub.sh --new-pin   make a new PIN and unpair every phone
#   bash scripts/phase1/60-tv-hub.sh --pin-off   testing: no PIN needed on the home network (back on after 24 h)
#   bash scripts/phase1/60-tv-hub.sh --pin-on    need the PIN again now
source "$(dirname "$0")/../lib.sh"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PORT=8080
UNIT="$HOME/.config/systemd/user/tv-hub.service"
AUTOSTART="$HOME/.config/autostart/tv-hub-kiosk.desktop"
MENU="$HOME/.local/share/applications/tv-home.desktop"
PIN_FILE="$HOME/.config/tv-hub/pin"
DEVICES="$HOME/.config/tv-hub/devices.json"
PIN_OFF="$HOME/.config/tv-hub/pin-off"
MODE="${1:-}"
case "$MODE" in ""|--kiosk|--no-kiosk|--remove|--pin|--new-pin|--pin-off|--pin-on) ;;
  *) die "Unknown option '$MODE'. Use --kiosk, --no-kiosk, --remove, --pin, --new-pin, --pin-off or --pin-on." ;; esac
if [ "$MODE" = "--pin-off" ]; then
  mkdir -p "$(dirname "$PIN_OFF")"
  ( umask 077; echo $(( $(date +%s) + 24 * 3600 )) > "$PIN_OFF" )
  warn "PIN is OFF: any device on the home network can use the remote until $(date -d @"$(cat "$PIN_OFF")" '+%a %H:%M'). Turn back on: bash $0 --pin-on"
  exit 0
fi
if [ "$MODE" = "--pin-on" ]; then
  rm -f "$PIN_OFF"
  ok "PIN is on: only paired phones can use the remote."
  exit 0
fi

if [ "$MODE" = "--pin" ]; then
  [ -s "$PIN_FILE" ] || die "No PIN yet: install the hub first (bash $0)"
  N=$(python3 -I -c 'import json, sys; print(len(json.load(open(sys.argv[1]))))' "$DEVICES" 2>/dev/null || echo 0)
  # Ask the running hub (it changes the PIN every day at 4 AM); the file is the fallback.
  P=$(curl -fsS --max-time 3 "http://127.0.0.1:8080/api/status" 2>/dev/null \
      | python3 -I -c 'import json, sys; print(json.load(sys.stdin).get("pin", ""))' 2>/dev/null || true)
  ok "Today's phone pairing PIN: ${P:-$(cat "$PIN_FILE")}   ($N phone(s) paired; a new PIN every day at 4 AM, paired phones stay paired)"
  exit 0
fi

if [ "$MODE" = "--new-pin" ]; then
  step "New PIN"
  mkdir -p "$(dirname "$PIN_FILE")"
  ( umask 077; python3 -I -c 'import secrets; print(f"{secrets.randbelow(10**6):06d}")' > "$PIN_FILE.tmp" )
  mv -f "$PIN_FILE.tmp" "$PIN_FILE"
  rm -f "$DEVICES"
  ok "New PIN: $(cat "$PIN_FILE"). All phones are unpaired and need the new PIN."
  exit 0
fi

if [ "$MODE" = "--remove" ]; then
  step "Remove TV Hub"
  systemctl --user disable --now tv-hub.service 2>/dev/null || true
  rm -f "$UNIT" "$AUTOSTART" "$MENU"
  systemctl --user daemon-reload
  ok "TV Hub removed (the code stays in $REPO/webui)"
  exit 0
fi

step "Pre-checks"
command -v python3 >/dev/null || die "python3 missing"
python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$REPO/webui/server.py" \
  || die "webui/server.py has a syntax error"
if ss -ltnH "sport = :$PORT" | grep -q . && ! systemctl --user is-active --quiet tv-hub.service; then
  die "Something else is already using port $PORT: $(ss -ltnpH "sport = :$PORT" | head -1)"
fi

step "Service (starts with the desktop login)"
mkdir -p "$(dirname "$UNIT")"
cat > "$UNIT" <<EOF
[Unit]
Description=TV Hub: TV home screen and phone remote (port $PORT)
Documentation=file://$REPO/docs/phase-1-media-station.md

[Service]
ExecStart=/usr/bin/python3 -I $REPO/webui/server.py
Environment=TVHUB_PORT=$PORT
Restart=on-failure
RestartSec=3
# Restarting the hub must not close apps it opened on the TV.
KillMode=process

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
systemctl --user enable tv-hub.service >/dev/null 2>&1
systemctl --user restart tv-hub.service

step "Menu item: TV Home"
mkdir -p "$(dirname "$MENU")"
cat > "$MENU" <<EOF
[Desktop Entry]
Type=Application
Name=TV Home
Comment=Full-screen home screen for the TV (TV Hub)
Exec=bash "$REPO/webui/tv-kiosk.sh"
Icon=video-display
Categories=AudioVideo;Video;
EOF
update-desktop-database "$(dirname "$MENU")" >/dev/null 2>&1 || true

step "Home screen at login"
case "$MODE" in
  --kiosk)
    mkdir -p "$(dirname "$AUTOSTART")"
    cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=TV Home (at login)
Exec=bash "$REPO/webui/tv-kiosk.sh"
X-GNOME-Autostart-enabled=true
EOF
    echo "The home screen will open on the TV at every login." ;;
  --no-kiosk)
    rm -f "$AUTOSTART"
    echo "The home screen will no longer open at login." ;;
  *)
    [ -f "$AUTOSTART" ] && echo "Opens at login: yes" || echo "Opens at login: no (turn on with --kiosk)" ;;
esac

step "Verify"
for _ in $(seq 1 10); do
  curl -fsS --max-time 2 -o /dev/null "http://127.0.0.1:$PORT/api/status" 2>/dev/null && break
  sleep 1
done
systemctl --user is-active --quiet tv-hub.service || die "Service not running: journalctl --user -u tv-hub -n 30"
curl -fsS --max-time 5 "http://127.0.0.1:$PORT/api/status" \
  | python3 -I -c 'import json, sys; s = json.load(sys.stdin); assert s["apps"]' \
  || die "Service is running but not answering: journalctl --user -u tv-hub -n 30"
if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null && ! command -v brave-browser >/dev/null; then
  warn "No browser for the TV home screen yet (1.2 / 1.5 install Brave and Chromium). The phone remote works now."
fi
if command -v ufw >/dev/null && UFW="$(sudo -n ufw status 2>/dev/null)" && grep -q "Status: active" <<<"$UFW" \
   && ! grep -qE "^$PORT/tcp +ALLOW" <<<"$UFW"; then
  warn "Firewall is on: allow the hub from the home network (see docs/phase-2-security-baseline.md, 2.4)."
fi
IP="$(hostname -I | awk '{print $1}')"
for _ in $(seq 1 5); do [ -s "$PIN_FILE" ] && break; sleep 1; done
ok "TV Hub running. Phone/PC: http://$IP:$PORT  (or http://$(hostname):$PORT)  TV: menu > Sound & Video > TV Home"
echo "Phone pairing PIN: $(cat "$PIN_FILE" 2>/dev/null || echo 'not made yet')  (show it again: bash $0 --pin)"
