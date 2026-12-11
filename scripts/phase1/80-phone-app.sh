#!/usr/bin/env bash
# 1.15 Phone app with voice: https on the TV Hub's port (8080, so no firewall change) and the
# Talk tab, which sends what you say to Claude Code on this Pi.
#   - Makes a home-network-only certificate authority in ~/.config/tv-hub/tls (owner-only,
#     never in the repo). Phones install its certificate once from http://<pi>:8080/setup.
#   - The assistant runs `claude -p` as cliff and may only run webui/tvctl.py (TV controls)
#     and web search. No API key anywhere.
# Safe to re-run. Needs 1.13 and 1.14, and Claude Code signed in on the Pi.
source "$(dirname "$0")/../lib.sh"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PORT=8080
TLS="$HOME/.config/tv-hub/tls"

step "Pre-checks"
systemctl --user is-active --quiet tv-hub.service || die "TV Hub isn't running. Do 1.13 first: bash scripts/phase1/60-tv-hub.sh"
if ! command -v openssl >/dev/null; then
  need_sudo; need_internet; apt_install openssl
fi
CLAUDE="$(command -v claude || ls "$HOME/.local/bin/claude" 2>/dev/null || true)"
[ -n "$CLAUDE" ] || die "Claude Code isn't installed for $(whoami) (expected ~/.local/bin/claude)."
echo "openssl: $(openssl version)"
echo "Claude Code: $("$CLAUDE" --version 2>/dev/null | head -1)"

step "Restart TV Hub with the new code (makes the certificate on first start)"
bash "$REPO/scripts/phase1/60-tv-hub.sh" >/dev/null || die "60-tv-hub.sh failed: see $LOG"
for _ in $(seq 1 15); do [ -s "$TLS/server.crt" ] && break; sleep 1; done
[ -s "$TLS/ca.crt" ] && [ -s "$TLS/server.crt" ] || die "No certificate made: journalctl --user -u tv-hub -n 30"
[ "$(stat -c %a "$TLS/ca.key")" = 600 ] || die "$TLS/ca.key should be owner-only (600)"

step "Verify https"
IP="$(hostname -I | awk '{print $1}')"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --cacert "$TLS/ca.crt" "https://$IP:$PORT/manifest.webmanifest" || true)
[ "$code" = 200 ] || die "https://$IP:$PORT doesn't answer with the Pi's certificate (got '$code'). journalctl --user -u tv-hub -n 30"
openssl x509 -in "$TLS/server.crt" -noout -ext subjectAltName | tail -1
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$PORT/tv")
[ "$code" = 200 ] || die "The TV home screen (plain http on localhost) stopped working (got '$code')"
ok "https works on port $PORT; plain http still works for the TV"

step "Verify the TV controls Claude may use"
python3 -I "$REPO/webui/tvctl.py" status >/dev/null || die "tvctl.py status failed"
ok "tvctl.py talks to the hub"

step "Verify the assistant (asks Claude one short question, takes up to a minute)"
reply=$(curl -s --max-time 150 -H 'X-TV-Hub: 1' -H 'Content-Type: application/json' \
  -d '{"text":"This is a setup test. Reply with only the word: ready"}' "http://127.0.0.1:$PORT/api/assistant")
echo "$reply" | python3 -I -c 'import json, sys; r = json.load(sys.stdin); print(r.get("reply") or r.get("error")); sys.exit(0 if r.get("ok") else 1)' \
  || die "The assistant didn't answer (see above and: journalctl --user -u tv-hub -n 30). If it says sign in, Jake runs 'claude' in PuTTY and signs in, then re-run this."
ok "Phone app ready. On each phone, at home: open http://$IP:$PORT/setup in Chrome and follow the 3 steps. PIN: $(cat "$HOME/.config/tv-hub/pin")"
