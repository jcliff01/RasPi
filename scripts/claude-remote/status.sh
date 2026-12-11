#!/usr/bin/env bash
# Status and health check for the claude-remote service (step 1.16). Read-only unless --check.
#   bash scripts/claude-remote/status.sh          one line: <word> <explanation>
#   bash scripts/claude-remote/status.sh --check  health check (the 5-minute timer runs this):
#                                                 restarts the service if it died or lost its tmux
# Words: not-installed, stopped, needs-answer, signed-out, waiting-network, retrying, running
set -uo pipefail

UNIT=claude-remote.service
SOCK=claude-remote
STATE="$HOME/.cache/claude-remote/state"
LOG="$HOME/raspi-logs/claude-remote.log"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

pane() { tmux -L "$SOCK" capture-pane -p -t rc 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 15; }

status() {
  if [ ! -f "$HOME/.config/systemd/user/$UNIT" ]; then
    echo "not-installed Step 1.16 hasn't been run"; return; fi
  if ! systemctl --user is-active --quiet "$UNIT"; then
    echo "stopped The service isn't running"; return; fi
  local screen word since detail
  screen="$(pane)"
  # A question waiting for an answer is at the bottom of the screen.
  if tail -n 2 <<<"$screen" | grep -qE '\(y/n\)|\[y/N\]|Spawn mode for this project|Trust .*\?'; then
    echo "needs-answer Claude is asking a question on the Pi: tmux -L $SOCK attach"; return; fi
  { read -r word since detail < "$STATE"; } 2>/dev/null || word=""
  if [ "$word" = retrying ] && { grep -qiE 'log ?in|sign in|subscription auth|setup-token' <<<"$screen" \
       || tail -n 10 "$LOG" 2>/dev/null | grep -qiE 'log ?in|sign in|subscription auth'; }; then
    echo "signed-out Claude on the Pi needs signing in again: run claude, then /login"; return; fi
  case "$word" in
    running)         echo "running since $(date -d "@$since" '+%a %H:%M')" ;;
    waiting-network) echo "waiting-network No internet on the Pi; Claude starts when it's back" ;;
    retrying)        echo "retrying ${detail:-Claude stopped and is starting again}" ;;
    *)               echo "running starting up" ;;
  esac
}

if [ "${1:-}" = "--check" ]; then
  [ -f "$HOME/.config/systemd/user/$UNIT" ] || exit 0
  systemctl --user is-enabled --quiet "$UNIT" || exit 0     # Jake turned it off on purpose
  if ! systemctl --user is-active --quiet "$UNIT" || ! tmux -L "$SOCK" has-session -t rc 2>/dev/null; then
    echo "$(date '+%F %T') health check: service down or tmux gone; restarting" >> "$LOG"
    systemctl --user reset-failed "$UNIT" 2>/dev/null || true
    systemctl --user restart "$UNIT"
  fi
  exit 0
fi

status
