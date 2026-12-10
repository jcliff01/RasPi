#!/usr/bin/env bash
# 1.5 Menu shortcuts: YouTube + YouTube Music in Brave, Spotify web player in Chromium.
# Spotify needs Widevine DRM: Raspberry Pi's Chromium has it (libwidevinecdm0); Brave on ARM Linux does not.
# Safe to re-run (files are overwritten with the same content).
source "$(dirname "$0")/../lib.sh"
need_sudo

APPS="$HOME/.local/share/applications"
mkdir -p "$APPS"

step "YouTube shortcuts (Brave)"
command -v brave-browser >/dev/null || die "Brave missing: run 20-brave.sh first"
cat > "$APPS/youtube-music-brave.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=YouTube Music
Comment=YouTube Music in Brave (ads blocked)
Exec=brave-browser --app=https://music.youtube.com
Icon=brave-browser
Categories=AudioVideo;Audio;Player;
EOF
cat > "$APPS/youtube-brave.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=YouTube (TV mode)
Comment=YouTube full screen in Brave (ads blocked)
Exec=brave-browser --start-fullscreen https://www.youtube.com
Icon=brave-browser
Categories=AudioVideo;Video;
EOF

step "Spotify shortcut (Chromium + Widevine)"
CHR="$(command -v chromium || command -v chromium-browser || true)"
if [ -z "$CHR" ]; then
  apt_install chromium || warn "Could not install Chromium"
  CHR="$(command -v chromium || command -v chromium-browser || true)"
fi
if [ -n "$CHR" ]; then
  apt_install libwidevinecdm0 || warn "Could not install Widevine; Spotify web may not play"
  cat > "$APPS/spotify-web.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Spotify (web)
Comment=Spotify web player in Chromium
Exec=$CHR --app=https://open.spotify.com
Icon=chromium
Categories=AudioVideo;Audio;Player;
EOF
else
  warn "Chromium not available: Spotify shortcut skipped"
fi

update-desktop-database "$APPS" >/dev/null 2>&1 || true

step "Verify"
for f in youtube-music-brave youtube-brave; do
  [ -f "$APPS/$f.desktop" ] || die "$f.desktop missing"
done
[ -f "$APPS/spotify-web.desktop" ] && ok "Spotify shortcut present" || warn "No Spotify shortcut"
dpkg -s libwidevinecdm0 >/dev/null 2>&1 && ok "Widevine installed" || warn "Widevine not installed"
ok "Shortcuts created in $APPS"
