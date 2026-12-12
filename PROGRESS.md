# Build progress for redcell03

Claude: tick a box only after its Verify check passes, then commit and push.
Add notes to the log at the bottom. Never write secrets here.

## Phase 0: Check the Pi (every session)
- [ ] `scripts/phase0-check.sh` passes (Pi 5, arm64, desktop, sudo, internet, free space)

## Phase 1: Media station
- [x] 1.1 System updated, base tools installed (`10-system-update.sh`)
- [x] 1.2 Brave installed (`20-brave.sh`)
- [x] 1.3 Flathub + Stremio installed (`30-stremio.sh`)
- [x] 1.4 RetroArch installed, ROM folders created (`40-retroarch.sh`)
- [x] 1.5 Menu shortcuts: YouTube, YouTube Music, Spotify (`50-shortcuts.sh`)
- [x] 1.6 `verify.sh` passes, Jake approved reboot, Pi rebooted
- [ ] 1.7 Jake checked on the TV: Stremio signed in, addons visible, 1080p stream plays smoothly
- [ ] 1.8 Jake checked: YouTube plays without ads, YouTube Music plays, Spotify plays
- [ ] 1.9 Stremio cache capped in Stremio settings (Jake, on the TV)
- [ ] 1.10 Controller paired, a test game runs in RetroArch
- [ ] 1.11 TV comfort: desktop auto-login on, apps pinned to taskbar
- [ ] 1.12 (Optional, Jake decides) Phone remote via KDE Connect (needs X11 switch)
- [ ] 1.13 TV Hub running (`60-tv-hub.sh`), remote works on Jake's phone, home screen on the TV
- [ ] 1.14 Phone remote (`70-phone-remote.sh`): arrows, touchpad and typing work from Jake's phone, saved to his home screen
- [ ] 1.15 Phone app with voice (`80-phone-app.sh`): https works, Jake's phone trusts the Pi's certificate, app installed, Talk answers and can control the TV
- [ ] 1.16 Claude on the phone, always on (`90-claude-remote.sh`): starts at boot, comes back by itself, Jake's Claude app shows redcell03 and it answers
- [ ] 1.17 TV control panel (`95-tv-panel.sh`): Menu tab shows on the TV, panel opens, moves and its buttons work (Jake checked)

## Phase 2: Security baseline (start only after phase 1 and Jake's OK)
- [x] 2.1 Automatic security updates
- [ ] 2.2 SSH key login works from Jake's PC (tested in a second window)
- [ ] 2.3 SSH passwords off (only after 2.2, with Jake's OK)
- [ ] 2.4 Firewall (ufw) on, SSH still reachable (on 2026-12-10; waiting for Jake to check PuTTY and the phone remote)
- [ ] 2.5 Separate limited `tv` user for the TV session (Jake decides)

## Phase 3+: Home server (plans only, see docs/later-phases.md)
- [ ] Decisions recorded below for each phase before any work

## Decisions from Jake
<!-- Format: YYYY-MM-DD: decision. No secrets, no account names. -->
- 2026-12-10: Use a local backup on the SD card for now; a USB backup drive is coming soon.

## Log
<!-- Format: YYYY-MM-DD: what happened, versions, errors and fixes. -->
- 2026-12-10: TV Hub (1.13) installed and running on port 8080, phone remote reachable on the home network. Not ticked yet: needs Jake to check it on his phone, and the TV home screen needs Brave/Chromium (1.2, 1.5).
- 2026-12-10: 1.1 done: 28 packages upgraded, base tools (curl, git, flatpak, bluez) present, no reboot needed.
- 2026-12-10: Added `scripts/backup-local.sh`: stopgap backup of /etc, boot config, home folder and package lists to `~/backups` on the SD card (newest 5 kept, owner-only). First backup 14 MB. Doesn't survive SD card failure; move to a USB drive (phase 4) when it arrives.
- 2026-12-10: 1.2 done: Brave Browser 159.1.101.63 from Brave's apt repo.
- 2026-12-10: 1.3 done: Stremio 1.3.1 from Flathub (first try failed: sudo timeout expired; Jake ran sudo -v). 18 GB free after.
- 2026-12-10: 1.4 done: RetroArch 1.22.2 from Flathub, can read ~/ROMs and /media; ROM folders created. 16 GB free after.
- 2026-12-10: 1.5 done: YouTube and YouTube Music shortcuts (Brave), Spotify (web) in Chromium with Widevine.
- 2026-12-10: TV Hub remote: added a read-only Pi health section (CPU, memory, swap, disks, temperature, power/throttling, busiest programs, signed-in sessions, devices using the remote).
- 2026-12-10: 1.6: verify.sh passed (all 11 checks); Jake approved the reboot; rebooting.
- 2026-12-10: Added 1.14 phone remote (Remote and Touchpad tabs in the TV Hub page, wtype/wlrctl/playerctl). Hub now asks each phone for a PIN once; re-run `60-tv-hub.sh` after pulling. Not run on the Pi yet.
- 2026-12-10: Pi came back after the reboot. Health and security check: temp 55 °C, not throttled, 16 GB free, no failed services. WayVNC for Pi Connect failed to start (shell access still works). Open: no firewall, SSH accepts passwords, rpcbind (NFS) listening on port 111.
- 2026-12-10: Jake OK'd starting phase 2 before phase 1's on-TV checks. 2.1 done: unattended-upgrades enabled and active, auto-installs Debian and Debian-Security updates daily. Raspberry Pi archive (kernel, firmware) and Flatpaks are not included: update those monthly by hand.
- 2026-12-10: 2.2 started: Jake's PuTTYgen public key (RSA 2048, rsa-key-20261210) added to ~/.ssh/authorized_keys. His test login still used the password (PuTTY didn't offer the key), so 2.2 isn't verified yet and 2.3 (passwords off) waits for it.
- 2026-12-10: 2.4: ufw installed and on. Deny incoming by default; allowed from 192.168.1.0/24 only: 22/tcp (SSH), 8080/tcp (TV Hub), 5353/udp (mDNS, so redcell03.local keeps working; not in the doc). Not ticked until Jake confirms a new PuTTY window and the phone remote work. More ports to come later: open each one only when needed.
- 2026-12-10: TV Hub Games tab: upload, list and delete ROMs in ~/ROMs/<console> from a paired phone or PC (raw upload with progress, per-console file types, no overwrite, 1.5 GB limit, keeps 3 GB free, BIOS also copied to RetroArch's system folder). `#games` in the URL opens the tab. Tested on a scratch server (upload, duplicates, bad names and types, cut-off upload, delete, unpaired = 401). Hub restarted with 60-tv-hub.sh, which also turned on the 1.14 PIN pairing; 60-tv-hub.sh no longer warns when the firewall already allows port 8080.
- 2026-12-10: TV Hub: PIN on/off switch for debugging (Apps tab "Phone PIN", or `60-tv-hub.sh --pin-off` / `--pin-on`). While off, any home-network device can use the remote; it switches back on by itself after 24 h; a paired device or the TV is needed to flip it. Jake asked for it off: switched off now, back on by itself Fri 03:05 unless turned on sooner.
- 2026-12-10: Rebuild on a fresh image (Debian 13). Claude ran 1.1-1.5, verify.sh, 60-tv-hub.sh and 70-phone-remote.sh over SSH from Jake's PC; all passed. Passwordless sudo added for the build (/etc/sudoers.d/010_cliff-nopasswd), to remove afterwards. Jake approved the reboot; rebooted fine. TV Home now opens at login (60-tv-hub.sh --kiosk). Fixed TV Hub browser detection: the newer Chromium rewrites its process title into one string, so the hub could not see open browser apps or the home screen ("Close all apps" missed them). Phase 2 not redone yet on the new image.
- 2026-12-10: New image, phase 2: 2.1 unattended-upgrades installed, enabled and active (both 20auto-upgrades lines "1"). 2.4 ufw on: deny incoming; allowed from 192.168.1.0/24 only: 22/tcp (SSH), 8080/tcp (TV Hub), 5353/udp (mDNS). Enabled behind a 5-minute auto-disable timer, disarmed after a fresh SSH login and the TV Hub worked from Jake's PC. Port 111 (rpcbind) and Stremio's 11470/12470 now blocked from the network. Not ticked until Jake confirms a new PuTTY window and Stremio streaming. PuTTY will warn that redcell03's host key changed: expected after the rebuild.
- 2026-12-11: Added 1.15 phone app with voice (not run on the Pi yet): https on the same port 8080 (no firewall change) with a name-constrained home CA in ~/.config/tv-hub/tls, /setup page for phones, offline "not at home" screen, Talk tab (Android speech-to-text, replies read aloud) that runs `claude -p` limited to webui/tvctl.py and web search. Tested on a scratch server: https with a trusted CA in Chromium, pairing over https, quick voice commands, dry-run assistant, offline screen. The real Claude call couldn't be tested off the Pi; 80-phone-app.sh checks it.
- 2026-12-11: Remote fixes after Jake said typing didn't come through: keys and text now go through webui/vkbd.py (built-in Wayland virtual keyboard, US layout, real key codes); wtype gave Chromium-based apps made-up key codes (e.g. first letter arrived as Escape). Tested in Chromium on labwc: text, Backspace, Enter, Ctrl+A all correct. New Keyboard tab (live typing, special keys, shortcuts, "write first" box) and dictation (needs 1.15 https). Tabs renamed: Touchpad -> Mouse. Non-repeating buttons now act on a tap, not on touch-down, so scrolling past them no longer presses them. Volume bar hides while the phone keyboard is up. Pairing PIN now changes daily at 4 AM; paired phones stay paired; today's PIN shows on the TV home screen and on paired phones. Re-run `60-tv-hub.sh` (or `70-phone-remote.sh`) after pulling.
- 2026-12-11: Sofa mode (Jake asked for bigger writing everywhere on the TV): Apps tab Normal / Big / Bigger, `tvctl.py sofa`, and voice ("make the writing bigger"). Scales the whole screen with wlr-randr (1080p: 1.5 or 2), so the desktop and every app grow; the TV home screen grows its own text to match. Kept across reboots by the hub; Normal restores the old scale. Tested on labwc here (scale changes, comes back after being reset, home screen at all three sizes). Re-run `70-phone-remote.sh` after pulling (adds wlr-randr if missing, restarts the hub).
- 2026-12-11: Mouse tab: pad now stands out (lighter blue tone, outline, dot grid, glow under each finger, live "Click"/"Scrolling" word) and gives tips based on how it's used (one-finger scrolling, long presses, slow pointer, typing after clicks). Tips are worked out on the phone only, each shown at most twice. Tested in a Pixel 7-sized browser.
- 2026-12-11: Jake's phone lost Claude Remote Control (it ran in a PuTTY window that closed). Added 1.16 (not run on the Pi yet): `claude-remote` user service runs `claude remote-control` in tmux from boot (linger), restarts it on exit or after network outages, 5-minute health check, and a Restart button in the TV Remote app's Apps tab. Tested here with a stand-in `claude`: first-run question detected, exit and back-off, signed-out detection, health check restart, TV Hub card and restart in dry run.
- 2026-12-12: Added 1.17 TV control panel (not run on the Pi yet): a see-through "☰ Menu" tab over every app that opens a big, movable panel (what's playing, open apps, volume, Wi-Fi, temperature, time; play/pause, volume, back, Esc, full screen, switch app, TV home, open/close apps, sofa mode). The round X Jake saw is Brave's own exit-full-screen button, not ours. Sofa mode fixes: the TV home screen now uses the real screen scale from the hub and shrinks to fit (its buttons went off screen); after any scale change (sofa mode or Screen Configuration) the hub fits open windows to the new screen (webui/windows.py); sofa mode no longer overrides a size picked by hand in Screen Configuration. Tested on labwc 0.7 here (headless): panel opens, drags, keys from its buttons reach the app underneath, fits at all sofa sizes; windows refit both ways. Run `bash scripts/phase1/95-tv-panel.sh` after pulling.
