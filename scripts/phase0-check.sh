#!/usr/bin/env bash
# Phase 0: read-only health check. Changes nothing. Run at the start of every session.
source "$(dirname "$0")/lib.sh"
trap - ERR
set +e
FAILS=0
fail() { echo -e "${RED}FAIL:${NC} $1"; FAILS=$((FAILS+1)); }

step "Hardware and OS"
MODEL="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo unknown)"
case "$MODEL" in *"Raspberry Pi 5"*) ok "Board: $MODEL" ;; *) fail "Board is '$MODEL', expected Raspberry Pi 5" ;; esac
[ "$(dpkg --print-architecture)" = "arm64" ] && ok "64-bit OS (arm64)" || fail "OS is not 64-bit: $(dpkg --print-architecture)"
. /etc/os-release; ok "OS: $PRETTY_NAME (${VERSION_CODENAME:-?})"
case "${VERSION_CODENAME:-}" in bookworm|trixie) : ;; *) warn "Untested OS version ${VERSION_CODENAME:-unknown}" ;; esac
MEM_MB=$(awk '/MemTotal/{print int($2/1024)}' /proc/meminfo); ok "RAM: ${MEM_MB} MB"
[ "$(hostname)" = "redcell03" ] && ok "Hostname redcell03" || warn "Hostname is $(hostname), expected redcell03"
[ "$(whoami)" = "cliff" ] && ok "User cliff" || warn "Running as $(whoami), expected cliff"

step "Desktop"
if ls /usr/share/wayland-sessions/*.desktop /usr/share/xsessions/*.desktop >/dev/null 2>&1; then
  ok "Desktop installed"
else
  fail "No desktop found (Lite image?). Phase 1 needs Raspberry Pi OS with desktop."
fi
SESSION=$(ps -eo comm | grep -m1 -E '^(labwc|wayfire|Xorg|lxsession)$' || true)
echo "Running desktop process: ${SESSION:-none (TV may be off or not logged in)}"

step "sudo, network, storage, temperature"
sudo -n true 2>/dev/null && ok "Passwordless sudo" || warn "sudo needs a password: Jake must run 'sudo -v' or run sudo commands himself"
curl -fsS --max-time 15 -o /dev/null https://deb.debian.org/ && ok "Internet" || fail "No internet"
IFACE=$(ip route show default 2>/dev/null | awk '{print $5; exit}'); echo "Default network: ${IFACE:-none}"
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
if   [ "$FREE_GB" -ge 6 ]; then ok "Free space ${FREE_GB} GB"
elif [ "$FREE_GB" -ge 3 ]; then warn "Free space only ${FREE_GB} GB"
else fail "Free space ${FREE_GB} GB, too low"; fi
free -h | sed -n '1,3p'
command -v vcgencmd >/dev/null && { vcgencmd measure_temp; T=$(vcgencmd get_throttled); echo "$T"; [ "$T" = "throttled=0x0" ] || warn "Throttling/undervoltage flags set: check power supply and cooling"; }

step "Already installed?"
command -v brave-browser >/dev/null && echo "  Brave: yes" || echo "  Brave: no"
flatpak info com.stremio.Stremio >/dev/null 2>&1 && echo "  Stremio: yes" || echo "  Stremio: no"
flatpak info org.libretro.RetroArch >/dev/null 2>&1 && echo "  RetroArch: yes" || echo "  RetroArch: no"
command -v kdeconnect-cli >/dev/null && echo "  KDE Connect: yes" || echo "  KDE Connect: no"
systemctl --user is-active --quiet tv-hub.service 2>/dev/null && echo "  TV Hub: running" || echo "  TV Hub: not running"

echo
if [ "$FAILS" -eq 0 ]; then ok "Phase 0 check passed"; exit 0; else echo -e "${RED}$FAILS problem(s). Fix before continuing.${NC}"; exit 1; fi
