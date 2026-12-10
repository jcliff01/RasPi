#!/usr/bin/env bash
# 1.1 Update the system and install base tools. 5-20 minutes. Safe to re-run.
source "$(dirname "$0")/../lib.sh"

step "Pre-checks"
need_sudo; need_internet; need_free_gb 6

step "apt update + full-upgrade (long)"
sudo apt-get update
sudo -E apt-get -y "${APT_OPTS[@]}" full-upgrade

step "Base tools"
apt_install curl ca-certificates git flatpak bluez

step "Verify"
command -v flatpak >/dev/null || die "flatpak missing"
command -v bluetoothctl >/dev/null || die "bluetoothctl missing"
if [ -f /var/run/reboot-required ]; then
  warn "A reboot is recommended (kernel/firmware updated). Ask Jake before rebooting; it can wait until 1.6."
fi
ok "System updated, base tools present"
