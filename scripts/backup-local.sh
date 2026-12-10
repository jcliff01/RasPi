#!/usr/bin/env bash
# Local backup to the SD card itself (~/backups). A stopgap until a USB backup drive arrives
# (see docs/later-phases.md, phase 4). It does NOT protect against the SD card dying.
# Saves: /etc, boot config, home folder (minus caches and big app data), installed package lists.
# The archives contain secrets (Wi-Fi password, SSH keys), so they are readable by cliff only.
# Safe to re-run; keeps the newest KEEP archives.
source "$(dirname "$0")/lib.sh"

DEST="$HOME/backups"
KEEP="${KEEP:-5}"
STAMP="$(date +%Y-%m-%d_%H%M%S)"
OUT="$DEST/redcell03_$STAMP.tar.gz"

step "Pre-checks"
need_sudo
need_free_gb 3
if pgrep -x apt-get >/dev/null || pgrep -x dpkg >/dev/null; then
  die "apt/dpkg is running (an update?). Wait for it to finish, then re-run."
fi
mkdir -p "$DEST"; chmod 700 "$DEST"

step "Package lists"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/pkg"
dpkg --get-selections > "$WORK/pkg/dpkg-selections.txt"
apt-mark showmanual > "$WORK/pkg/apt-manual.txt"
if command -v flatpak >/dev/null; then flatpak list --app --columns=application,origin > "$WORK/pkg/flatpak.txt" || true; fi
crontab -l > "$WORK/pkg/crontab-cliff.txt" 2>/dev/null || true
uname -a > "$WORK/pkg/uname.txt"

step "Archive (a few minutes)"
# sudo so /etc files only root can read are included; the archive is then given to cliff.
sudo tar -czf "$OUT" --warning=no-file-changed --ignore-failed-read \
  --exclude="$HOME/backups" \
  --exclude="$HOME/.cache" \
  --exclude="$HOME/.local/share/flatpak" \
  --exclude="$HOME/.local/share/claude" \
  --exclude="$HOME/.local/bin" \
  --exclude="$HOME/.var/app/*/cache" \
  --exclude="$HOME/.local/share/Trash" \
  --exclude="$HOME/ROMs" \
  --exclude="$HOME/.config/BraveSoftware/*/*/Cache" \
  --exclude="$HOME/.config/BraveSoftware/*/*/Code Cache" \
  /etc /boot/firmware/config.txt /boot/firmware/cmdline.txt "$HOME" \
  -C "$WORK" pkg || [ $? -eq 1 ]   # exit 1 = "some files changed while reading": fine
sudo chown "$(id -u):$(id -g)" "$OUT"
chmod 600 "$OUT"

step "Keep newest $KEEP"
ls -1t "$DEST"/redcell03_*.tar.gz | tail -n +$((KEEP + 1)) | while read -r old; do
  rm -f -- "$old"; echo "Removed old backup: $(basename "$old")"
done

step "Verify"
tar -tzf "$OUT" >/dev/null || die "Archive is unreadable: $OUT"
tar -tzf "$OUT" etc/fstab >/dev/null 2>&1 || die "Archive is missing /etc"
ok "Backup saved: $OUT ($(du -h "$OUT" | cut -f1)). $(ls -1 "$DEST"/redcell03_*.tar.gz | wc -l) kept in $DEST"
