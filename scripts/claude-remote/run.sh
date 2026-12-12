#!/usr/bin/env bash
# Keeps `claude remote-control` running. Started by the claude-remote user service inside a
# private tmux session (tmux gives Claude a real terminal, so its first-run questions can be
# answered by attaching: tmux -L claude-remote attach). Don't run this by hand.
# The installer (scripts/phase1/90-claude-remote.sh) copies this file to
# ~/.local/share/claude-remote/, so a `git pull` never changes it while it runs.
#
# - Waits for the internet before starting Claude.
# - When Claude exits (Ctrl+C, the ~10-minute network-outage limit, a crash), it starts again.
#   A restart within about 4 hours brings back the same sessions on the phone.
# - Quick repeated failures (signed out, not trusted yet) back off up to 5 minutes.
# - Writes one-line state to ~/.cache/claude-remote/state and events to
#   ~/raspi-logs/claude-remote.log. Never logs Claude's conversation.
set -uo pipefail

REPO="${CLAUDE_REMOTE_DIR:-$HOME/RasPi}"   # the folder Claude works in (set by the service)
STATE_DIR="$HOME/.cache/claude-remote"
STATE="$STATE_DIR/state"
LOG="$HOME/raspi-logs/claude-remote.log"
NAME="${CLAUDE_REMOTE_NAME:-$(hostname)}"
CAPACITY="${CLAUDE_REMOTE_CAPACITY:-2}"   # 4 GB RAM: at most 2 phone sessions at once
mkdir -p "$STATE_DIR" "$(dirname "$LOG")"

# Remote Control only works with the claude.ai sign-in, never with an API key or a long-lived token.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_OAUTH_TOKEN
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

log()   { echo "$(date '+%F %T') $*" >> "$LOG"; }
state() { echo "$1 $(date +%s) ${2:-}" > "$STATE.tmp" && mv -f "$STATE.tmp" "$STATE"; }

# Keep the log small on the SD card: last ~2000 lines.
if [ -f "$LOG" ] && [ "$(wc -l < "$LOG")" -gt 4000 ]; then
  tail -n 2000 "$LOG" > "$LOG.tmp" && mv -f "$LOG.tmp" "$LOG"
fi

online() {
  # Any HTTP answer from Anthropic counts as online (curl prints 000 when there's no connection).
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 https://api.anthropic.com/ 2>/dev/null || true)
  [ -n "$code" ] && [ "$code" != 000 ]
}

cd "$REPO" || { log "repo folder $REPO missing"; state stopped "repo folder missing"; sleep 60; exit 1; }
log "service started (name=$NAME, capacity=$CAPACITY)"
fails=0
while true; do
  if ! online; then
    state waiting-network
    log "no internet; waiting"
    until online; do sleep 15; done
    log "internet is back"
  fi

  clear
  echo "Claude Remote Control for $NAME. Started $(date '+%a %H:%M') by the claude-remote service."
  echo "To leave this screen without stopping Claude: press Ctrl+B, then D."
  echo
  state running
  started=$(date +%s)
  claude remote-control --name "$NAME" --spawn same-dir --capacity "$CAPACITY"
  code=$?
  ran=$(( $(date +%s) - started ))

  # What Claude printed last (errors, prompts); only the end of the screen, never the conversation log.
  tail_text="$(tmux capture-pane -p 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 8 || true)"
  log "claude remote-control exited (code $code) after ${ran}s"
  [ -n "$tail_text" ] && printf '%s\n' "$tail_text" | sed 's/^/    | /' >> "$LOG"

  if [ "$ran" -lt 120 ]; then fails=$((fails + 1)); else fails=0; fi
  wait_s=$(( 10 * (1 << (fails > 5 ? 5 : fails)) ))
  [ "$wait_s" -gt 300 ] && wait_s=300
  state retrying "exit $code, next try in ${wait_s}s"
  echo
  echo "Claude stopped (code $code). Starting again in ${wait_s} seconds..."
  sleep "$wait_s"
done
