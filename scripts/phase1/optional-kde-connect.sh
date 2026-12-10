#!/usr/bin/env bash
# 1.12 OPTIONAL: phone remote with KDE Connect. Run only after Jake says yes.
# KDE Connect's remote mouse/keyboard doesn't work on the default labwc (Wayland) desktop
# (KDE bug 508079), so the desktop must be switched to X11. The switch itself is done with
# raspi-config and needs Jake's OK plus a reboot; this script only installs and reports.
source "$(dirname "$0")/../lib.sh"
need_sudo; need_internet

step "Install KDE Connect"
command -v kdeconnect-cli >/dev/null 2>&1 || apt_install kdeconnect

step "Firewall note"
if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  warn "ufw is active: KDE Connect needs ports 1714-1764 tcp+udp from the home network."
fi

step "Desktop type"
SESSION=$(ps -eo comm | grep -m1 -E '^(labwc|wayfire|Xorg)$' || true)
echo "Current desktop process: ${SESSION:-unknown}"
if [ "$SESSION" != "Xorg" ]; then
  warn "Not on X11. With Jake's OK: sudo raspi-config nonint do_wayland W1  (W1 = X11), then reboot."
  warn "If that command fails, use: sudo raspi-config > Advanced Options > Wayland > X11."
fi

step "Verify"
command -v kdeconnect-cli >/dev/null || die "KDE Connect did not install"
ok "KDE Connect installed. After X11 + reboot, pair from the phone app (same Wi-Fi), then: kdeconnect-cli -l"
