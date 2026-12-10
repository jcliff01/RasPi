#!/usr/bin/env bash
# Shared helpers for the redcell03 build scripts. Source this; don't run it.
# Every script: runs as the normal user (not root), is safe to re-run,
# prints PASS/FAIL lines, and appends to ~/raspi-logs/build.log.

set -Eeuo pipefail

LOG_DIR="$HOME/raspi-logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/build.log"
exec > >(tee -a "$LOG") 2>&1

GREEN='\033[1;32m'; RED='\033[1;31m'; YEL='\033[1;33m'; NC='\033[0m'
SCRIPT_NAME="$(basename "${BASH_SOURCE[1]:-$0}")"
STEP="starting"

step() { STEP="$1"; echo; echo -e "${GREEN}==> [$SCRIPT_NAME] $1${NC}"; }
ok()   { echo -e "${GREEN}PASS:${NC} $1"; }
warn() { echo -e "${YEL}WARNING:${NC} $1"; }
die()  { echo -e "${RED}FAIL:${NC} $1"; echo "Log: $LOG"; exit 1; }

trap 'echo -e "${RED}ERROR in [$SCRIPT_NAME] during: ${STEP}${NC} (see $LOG)"; exit 1' ERR

echo "=== [$SCRIPT_NAME] started $(date -Is) ==="

[ "$(id -u)" -ne 0 ] || die "Don't run as root or with sudo. Run as cliff: bash $0"

need_sudo() {
  if ! sudo -n true 2>/dev/null; then
    die "sudo needs a password. Ask Jake to run 'sudo -v' in his own terminal, or run this script himself."
  fi
}

need_internet() {
  curl -fsS --max-time 15 -o /dev/null https://deb.debian.org/ \
    || die "No internet. Check Wi-Fi: ping -c 3 deb.debian.org"
}

need_free_gb() {
  local want="$1" have
  have=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
  [ "$have" -ge "$want" ] || die "Need ${want} GB free on the SD card, have ${have} GB."
  echo "Free space: ${have} GB"
}

export DEBIAN_FRONTEND=noninteractive
# Keep existing config files instead of stopping to ask (nobody is there to answer in the background).
APT_OPTS=(-o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)
apt_install() { sudo -E apt-get -y "${APT_OPTS[@]}" install "$@"; }
