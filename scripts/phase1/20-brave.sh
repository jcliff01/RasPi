#!/usr/bin/env bash
# 1.2 Install Brave from Brave's official apt repository (https://brave.com/linux/). Safe to re-run.
source "$(dirname "$0")/../lib.sh"

step "Pre-checks"
need_sudo; need_internet

step "Brave repository + install"
if command -v brave-browser >/dev/null 2>&1; then
  echo "Brave already installed."
else
  sudo curl -fsSLo /usr/share/keyrings/brave-browser-archive-keyring.gpg \
       https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg
  sudo curl -fsSLo /etc/apt/sources.list.d/brave-browser-release.sources \
       https://brave-browser-apt-release.s3.brave.com/brave-browser.sources
  sudo apt-get update
  apt_install brave-browser
fi

step "Verify"
command -v brave-browser >/dev/null || die "Brave did not install"
ok "Brave: $(brave-browser --version 2>/dev/null || echo installed)"
