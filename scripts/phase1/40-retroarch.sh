#!/usr/bin/env bash
# 1.4 RetroArch from Flathub (org.libretro.RetroArch, aarch64) + ROM folders. Safe to re-run.
# Note: RetroPie does not support current Raspberry Pi OS, so we use RetroArch directly.
source "$(dirname "$0")/../lib.sh"

step "Pre-checks"
need_sudo; need_internet; need_free_gb 3
sudo flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

step "RetroArch"
if flatpak info org.libretro.RetroArch >/dev/null 2>&1; then
  echo "RetroArch already installed."
else
  sudo flatpak install -y --noninteractive flathub org.libretro.RetroArch
fi
# Let RetroArch read ~/ROMs and USB sticks under /media
sudo flatpak override --filesystem=home --filesystem=/media org.libretro.RetroArch

step "ROM folders"
for d in nes snes gb gbc gba megadrive mastersystem gamegear n64 psx atari2600 arcade pcengine bios; do
  mkdir -p "$HOME/ROMs/$d"
done
cat > "$HOME/ROMs/README.txt" <<'EOF'
Put game files (ROMs) that you legally own in the matching folder:
  nes, snes, gb, gbc, gba, megadrive (Genesis), mastersystem, gamegear,
  n64, psx (PlayStation 1), atari2600, arcade, pcengine
Easiest: the Games tab of the TV remote (http://redcell03:8080/#games) uploads them for you.
PlayStation BIOS files go in "bios" and must also be copied to
  ~/.var/app/org.libretro.RetroArch/config/retroarch/system/
Then in RetroArch: Import Content > Scan Directory > choose ~/ROMs
EOF
mkdir -p "$HOME/.var/app/org.libretro.RetroArch/config/retroarch/system"

step "Verify"
flatpak info org.libretro.RetroArch >/dev/null 2>&1 || die "RetroArch did not install"
[ -d "$HOME/ROMs/snes" ] || die "ROM folders missing"
ok "RetroArch: $(flatpak info org.libretro.RetroArch | awk -F': *' '/Version/{print $2; exit}'), ROM folders in ~/ROMs"
