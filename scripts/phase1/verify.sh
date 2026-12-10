#!/usr/bin/env bash
# 1.6 Check everything phase 1 installs. Read-only. Prints a summary.
source "$(dirname "$0")/../lib.sh"
trap - ERR
set +e
F=0
chk() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else echo -e "${RED}FAIL:${NC} $1"; F=$((F+1)); fi; }

step "Phase 1 checks"
APPS="$HOME/.local/share/applications"
chk "Brave installed"               "command -v brave-browser"
chk "Flathub remote"                "flatpak remotes | grep -q flathub"
chk "Stremio installed"             "flatpak info com.stremio.Stremio"
chk "RetroArch installed"           "flatpak info org.libretro.RetroArch"
chk "RetroArch can read home"       "flatpak override --show org.libretro.RetroArch 2>/dev/null | grep -q home || sudo flatpak override --show org.libretro.RetroArch | grep -q home"
chk "ROM folders"                   "test -d $HOME/ROMs/snes -a -d $HOME/ROMs/psx"
chk "YouTube Music shortcut"        "test -f $APPS/youtube-music-brave.desktop"
chk "YouTube shortcut"              "test -f $APPS/youtube-brave.desktop"
chk "Spotify shortcut"              "test -f $APPS/spotify-web.desktop"
chk "Widevine for Spotify"          "dpkg -s libwidevinecdm0"
chk "Bluetooth service running"     "systemctl is-active bluetooth"

echo; df -h / | tail -1 | awk '{print "SD card: "$4" free of "$2}'
[ -f /var/run/reboot-required ] && warn "Reboot pending (ask Jake)"
echo
[ "$F" -eq 0 ] && ok "Phase 1 install verified" || { echo -e "${RED}$F check(s) failed${NC}"; exit 1; }
