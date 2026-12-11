#!/usr/bin/env bash
# 1.16 Claude Remote Control, always on: Claude Code on this Pi stays reachable from the Claude
# app on Jake's phone (Code tab) and claude.ai/code, starts at boot, and comes back by itself.
#   - A user service (claude-remote) runs `claude remote-control` in ~/RasPi inside a private
#     tmux session, so it has a real terminal but no PuTTY window has to stay open.
#   - It waits for Wi-Fi, restarts Claude whenever it stops (including after the ~10-minute
#     network-outage limit), and a 5-minute health check restarts the service if it died.
#   - "Linger" lets it run from boot, before anyone logs in (one sudo command).
# Uses the Pi's claude.ai sign-in (Remote Control can't use API keys). Safe to re-run.
#   bash scripts/phase1/90-claude-remote.sh            install or update, start, verify
#   bash scripts/phase1/90-claude-remote.sh --status   is it running? (read-only)
#   bash scripts/phase1/90-claude-remote.sh --restart  restart it (stops anything Claude is doing remotely)
#   bash scripts/phase1/90-claude-remote.sh --stop     turn it off until --start (also not at boot)
#   bash scripts/phase1/90-claude-remote.sh --start    turn it back on
#   bash scripts/phase1/90-claude-remote.sh --remove   remove the service and timer
source "$(dirname "$0")/../lib.sh"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT="$UNIT_DIR/claude-remote.service"
CHECK_UNIT="$UNIT_DIR/claude-remote-check.service"
TIMER="$UNIT_DIR/claude-remote-check.timer"
SHARE="$HOME/.local/share/claude-remote"
SOCK=claude-remote
MODE="${1:-}"
case "$MODE" in ""|--status|--restart|--stop|--start|--remove) ;;
  *) die "Unknown option '$MODE'. Use --status, --restart, --stop, --start or --remove." ;; esac

status_line() { bash "$REPO/scripts/claude-remote/status.sh"; }

# Is this script itself running inside the service (Claude working from the phone)?
# Then restarting the service would cut off the very session that is running it.
inside_service() {
  grep -q 'claude-remote.service' /proc/self/cgroup 2>/dev/null || [[ "${TMUX:-}" == *"/$SOCK,"* ]]
}
refuse_if_inside() {
  if inside_service; then
    warn "This Claude session is running inside the claude-remote service, so it can't $1 itself."
    echo "Jake: in PuTTY (or a terminal on the TV) run:  bash $REPO/scripts/phase1/90-claude-remote.sh $2"
    echo "Or on the phone: TV Remote app > Apps > Claude on your phone > Restart."
    exit 0
  fi
}

# `claude remote-control` servers that this service didn't start (e.g. one started by hand in PuTTY).
other_servers() {
  local pid
  for pid in $(pgrep -u "$(id -u)" -f 'claude (remote-control|rc)( |$)' || true); do
    grep -q 'claude-remote.service' "/proc/$pid/cgroup" 2>/dev/null && continue
    echo "$pid $(readlink "/proc/$pid/cwd" 2>/dev/null)"
  done
}

case "$MODE" in
  --status)
    echo "Claude remote: $(status_line)"
    [ -f "$HOME/raspi-logs/claude-remote.log" ] && { echo "Last events:"; tail -n 5 "$HOME/raspi-logs/claude-remote.log"; }
    exit 0 ;;
  --restart|--start)
    refuse_if_inside restart "$MODE"
    [ -f "$UNIT" ] || die "Not installed yet: bash $0"
    systemctl --user enable --now claude-remote-check.timer >/dev/null 2>&1
    systemctl --user enable claude-remote.service >/dev/null 2>&1
    systemctl --user reset-failed claude-remote.service 2>/dev/null || true
    systemctl --user restart claude-remote.service
    sleep 5; ok "Claude remote: $(status_line)"
    exit 0 ;;
  --stop)
    refuse_if_inside stop --stop
    systemctl --user disable --now claude-remote-check.timer claude-remote.service >/dev/null 2>&1 || true
    ok "Claude remote is off (also after a reboot). Turn it back on: bash $0 --start"
    exit 0 ;;
  --remove)
    refuse_if_inside remove --remove
    step "Remove the claude-remote service"
    systemctl --user disable --now claude-remote-check.timer claude-remote.service >/dev/null 2>&1 || true
    rm -f "$UNIT" "$CHECK_UNIT" "$TIMER"
    rm -rf "$SHARE"
    systemctl --user daemon-reload
    ok "Removed. (Linger stays on; it's harmless. Turn off: sudo loginctl disable-linger $(whoami))"
    exit 0 ;;
esac

step "Pre-checks"
CLAUDE="$(command -v claude || ls "$HOME/.local/bin/claude" 2>/dev/null || true)"
[ -n "$CLAUDE" ] || die "Claude Code isn't installed for $(whoami) (expected ~/.local/bin/claude)."
echo "Claude Code: $("$CLAUDE" --version 2>/dev/null | head -1)"
if ! command -v tmux >/dev/null; then
  need_sudo; need_internet; apt_install tmux
fi
echo "tmux: $(tmux -V)"
# Remote Control needs the normal claude.ai sign-in. An API key or `claude setup-token` token breaks it.
if auth="$("$CLAUDE" auth status 2>/dev/null)"; then
  if grep -qiE '"loggedIn": *false' <<<"$auth"; then
    die "Claude on the Pi isn't signed in. Jake: in PuTTY run 'claude', type /login, sign in, then re-run this."
  fi
  grep -qiE 'api.?key|"authMethod": *"(oauth_token|token)' <<<"$auth" \
    && warn "Claude seems to use an API key or token. Remote Control needs the claude.ai sign-in (/login)."
fi
for f in "$HOME/.bashrc" "$HOME/.profile" "$HOME/.claude/settings.json"; do
  [ -f "$f" ] && grep -qE 'ANTHROPIC_API_KEY|CLAUDE_CODE_OAUTH_TOKEN|apiKeyHelper' "$f" \
    && warn "$f sets an API key or token. The service ignores it, but Remote Control won't work in a shell that uses it."
done

step "Start at boot without a login (linger)"
if [ "$(loginctl show-user "$(whoami)" -p Linger --value 2>/dev/null)" = yes ]; then
  echo "Linger already on"
else
  need_sudo
  sudo loginctl enable-linger "$(whoami)"
  [ "$(loginctl show-user "$(whoami)" -p Linger --value)" = yes ] || die "Couldn't turn on linger"
  echo "Linger turned on: $(whoami)'s services now start at boot"
fi

step "Service files"
mkdir -p "$UNIT_DIR" "$SHARE"
changed=0
for f in run.sh status.sh; do
  if ! cmp -s "$REPO/scripts/claude-remote/$f" "$SHARE/$f"; then
    install -m 755 "$REPO/scripts/claude-remote/$f" "$SHARE/$f"; changed=1
  fi
done
new_unit="$(cat <<EOF
[Unit]
Description=Claude Remote Control for $(hostname) (phone app and claude.ai/code)
Documentation=file://$REPO/docs/phase-1-media-station.md
# Never give up restarting.
StartLimitIntervalSec=0

[Service]
Type=forking
Environment=CLAUDE_REMOTE_DIR=$REPO
Environment=PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
# A private tmux (its own socket, no ~/.tmux.conf). See or answer Claude: tmux -L $SOCK attach
ExecStart=/usr/bin/tmux -L $SOCK -f /dev/null new-session -d -s rc -x 120 -y 40 /bin/bash $SHARE/run.sh
ExecStop=/usr/bin/tmux -L $SOCK kill-server
Restart=always
RestartSec=20
TimeoutStopSec=20

[Install]
WantedBy=default.target
EOF
)"
if [ "$new_unit" != "$(cat "$UNIT" 2>/dev/null)" ]; then printf '%s\n' "$new_unit" > "$UNIT"; changed=1; fi
cat > "$CHECK_UNIT" <<EOF
[Unit]
Description=Health check for the Claude Remote Control service

[Service]
Type=oneshot
ExecStart=/bin/bash $SHARE/status.sh --check
EOF
cat > "$TIMER" <<EOF
[Unit]
Description=Check the Claude Remote Control service every 5 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable claude-remote.service >/dev/null 2>&1
systemctl --user enable --now claude-remote-check.timer >/dev/null 2>&1
echo "Service enabled (starts at boot); health check every 5 minutes"

step "Start"
others="$(other_servers)"
if inside_service; then
  [ "$changed" = 1 ] && warn "New service files are installed but not loaded: this session runs inside the service. They load at the next restart (phone app > Apps > Claude on your phone > Restart, or reboot)."
elif [ -n "$others" ]; then
  warn "Another Claude remote is already running, started by hand (PID and folder):"
  echo "$others"
  echo "Leaving it alone so nothing in use gets cut off. The service starts at the next boot, or now if"
  echo "Jake closes that one (Ctrl+C in its window) and runs: bash $0 --restart"
  exit 0
elif [ "$changed" = 1 ] || ! systemctl --user is-active --quiet claude-remote.service; then
  systemctl --user reset-failed claude-remote.service 2>/dev/null || true
  systemctl --user restart claude-remote.service
  echo "Started"
else
  echo "Already running and up to date"
fi

step "Verify"
for _ in $(seq 1 30); do
  s="$(status_line)"
  case "$s" in running\ since*|needs-answer*|signed-out*) break ;; esac
  sleep 2
done
echo "Status: $s"
case "$s" in
  needs-answer*)
    warn "Claude is waiting for a one-time answer on the Pi (first run only)."
    echo "Jake, in PuTTY:"
    echo "  1. Type:  tmux -L $SOCK attach"
    echo "  2. Claude asks 'Enable Remote Control? (y/n)' (and maybe whether to trust ~/RasPi): press y, then Enter."
    echo "  3. Press Ctrl+B, then D, to leave it running. Then re-run this script to verify."
    exit 1 ;;
  signed-out*) die "Claude on the Pi needs signing in: in PuTTY run 'claude', type /login, sign in, then: bash $0 --restart" ;;
  running\ since*) ;;
  *) die "Not running ($s). Look: tmux -L $SOCK attach   and  tail -n 20 ~/raspi-logs/claude-remote.log" ;;
esac
sleep 15   # still up after 15 s, so it didn't just fail at startup?
s="$(status_line)"
case "$s" in running\ since*) ;; *) die "Claude stopped soon after starting ($s). tail -n 20 ~/raspi-logs/claude-remote.log" ;; esac
pgrep -u "$(id -u)" -f 'claude remote-control' >/dev/null || die "No claude remote-control process. tmux -L $SOCK attach"
[ "$(systemctl --user is-enabled claude-remote.service)" = enabled ] || die "Service not enabled for boot"
systemctl --user is-active --quiet claude-remote-check.timer || die "Health check timer not active"
ok "Claude remote is on and starts at boot. Phone: Claude app > Code > '$(hostname)' (green dot)."
