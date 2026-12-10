#!/usr/bin/env bash
# 1.3 Flathub + Stremio (com.stremio.Stremio has an aarch64 build). Big download: 5-30 minutes.
# Run in the background and poll the log. Safe to re-run.
source "$(dirname "$0")/../lib.sh"

step "Pre-checks"
need_sudo; need_internet; need_free_gb 4

step "Flathub"
sudo flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

step "Stremio (long)"
if flatpak info com.stremio.Stremio >/dev/null 2>&1; then
  echo "Stremio already installed; checking for updates."
  sudo flatpak update -y --noninteractive com.stremio.Stremio || warn "Update check failed; installed version kept."
else
  sudo flatpak install -y --noninteractive flathub com.stremio.Stremio
fi

step "Verify"
flatpak info com.stremio.Stremio >/dev/null 2>&1 || die "Stremio did not install"
ok "Stremio: $(flatpak info com.stremio.Stremio | awk -F': *' '/Version/{print $2; exit}')"
