# Phase 1: Media station

**Goal:** the Pi on the TV plays Stremio (with addons), YouTube and YouTube Music in Brave with
ads blocked, Spotify, and retro games in RetroArch with a controller.

**Decisions already made (don't revisit unless something fails):**

- Raspberry Pi OS desktop, not LibreELEC/Kodi (Kodi can't run Brave).
- Stremio from Flathub (`com.stremio.Stremio`, has an arm64 build, includes the streaming server).
- Brave from Brave's official apt repo. Shields blocks YouTube ads with no extension.
- Spotify web player in **Chromium**, not Brave: Brave on ARM Linux lacks Widevine DRM, which
  Spotify needs. Raspberry Pi's Chromium gets it from `libwidevinecdm0`.
- RetroArch from Flathub (`org.libretro.RetroArch`). RetroPie doesn't support current Pi OS.
- Everything installed so far is untested on this exact Pi. If a step fails, fix it and record
  the fix in `PROGRESS.md`.

Run all scripts from the repo root. Long ones go in the background (see CLAUDE.md, "Long jobs").
Logs: `~/raspi-logs/build.log` plus the `.out` file you redirect to. Create the folder first
(safe to repeat): `mkdir -p ~/raspi-logs`.

---

## 1.1 Update the system (5 to 20 min)

```bash
nohup bash scripts/phase1/10-system-update.sh > ~/raspi-logs/10.out 2>&1 &
```
**Verify:** `tail ~/raspi-logs/10.out` ends with `PASS: System updated, base tools present`.
If it says a reboot is recommended, note it; the reboot happens at 1.6 with Jake's OK.

## 1.2 Brave (2 to 5 min)

```bash
bash scripts/phase1/20-brave.sh
```
**Verify:** ends with `PASS: Brave: ...`.

## 1.3 Stremio (5 to 30 min, big download)

```bash
nohup bash scripts/phase1/30-stremio.sh > ~/raspi-logs/30.out 2>&1 &
```
**Verify:** `PASS: Stremio: <version>`. If the Flathub download stalls, re-run; Flatpak resumes.

## 1.4 RetroArch and ROM folders (3 to 10 min)

```bash
nohup bash scripts/phase1/40-retroarch.sh > ~/raspi-logs/40.out 2>&1 &
```
**Verify:** `PASS: RetroArch: <version>, ROM folders in ~/ROMs`.

## 1.5 Menu shortcuts (1 to 3 min)

```bash
bash scripts/phase1/50-shortcuts.sh
```
**Verify:** `PASS: Shortcuts created`. A warning about Widevine means Spotify may not play;
record it and continue (Spotify is the least important app).

## 1.6 Verify everything, then reboot

```bash
bash scripts/phase1/verify.sh
```
**Verify:** `PASS: Phase 1 install verified`.
Then ask Jake: "Everything's installed. OK to reboot? The TV goes blank for about a minute."
Only after he says yes: `sudo reboot`. You'll be disconnected; Jake restarts `claude` afterwards.

## 1.7 to 1.9 Jake checks on the TV

Walk Jake through these one at a time (full instructions for him are in `docs/using-the-tv.md`).
Tick each only when he confirms.

- **1.7 Stremio:** Raspberry menu > Sound & Video > Stremio. Sign in. Addons attach to his
  Stremio account, so ones added on his phone appear automatically. Play something at 1080p
  for a few minutes. While it plays, you can check `vcgencmd measure_temp` and
  `vcgencmd get_throttled` and `free -h`.
- **1.8 YouTube, YouTube Music, Spotify:** open each from Sound & Video, sign in, confirm no
  ads on YouTube (Brave Shields must be up: the lion icon). Spotify must actually play audio.
  - If YouTube shows ads: update Brave (`sudo apt-get install --only-upgrade brave-browser`);
    YouTube and Brave's filters change often. Fallback: Firefox or Chromium with uBlock Origin Lite.
  - If Spotify says playback isn't enabled: Widevine is missing or Chromium needs a restart.
    Check `dpkg -s libwidevinecdm0`. Optional alternative if Jake has Spotify Premium:
    a Spotify Connect receiver (e.g. raspotify) so he plays from the phone app to the Pi.
    Research its current arm64 install steps first, and ask Jake before installing.
- **1.9 Stremio cache:** in Stremio Settings > Streaming, set the cache to the smallest option
  (or 2 GB at most). The SD card is small and wears out under constant writes.

**Legal note to mention once:** Stremio is legal; many third-party addons stream unlicensed
content. That's Jake's call, but say it plainly once and don't install addons yourself.

## 1.10 Controller and first game

**Pairing (Bluetooth).** Easiest for Jake: Bluetooth icon at top right of the TV screen > Add
Device. Or you can do it over SSH while he holds the controller in pairing mode
(Xbox: hold the pair button; PS4/PS5: hold Share + PS until the light flashes; 8BitDo: see manual):

```bash
bluetoothctl --timeout 20 scan on      # note the controller's MAC address
bluetoothctl pair   <MAC>
bluetoothctl trust  <MAC>
bluetoothctl connect <MAC>
```
**Verify:** `bluetoothctl info <MAC>` shows `Connected: yes`. USB controllers just plug in
(check with `ls /dev/input/js*`).

**ROMs.** Jake copies games he owns from his PC (PSCP or WinSCP) into `~/ROMs/<console>/`.
See `docs/using-the-tv.md`. Never download ROMs yourself.

**RetroArch first run (Jake, on the TV):** Online Updater > Core Downloader (e.g. Snes9x,
Nestopia, mGBA, Genesis Plus GX, PCSX ReARMed, Mupen64Plus-Next), then Update Core Info Files
and Update Databases, then Import Content > Scan Directory > `/home/cliff/ROMs`.
**Verify:** Jake plays a game with the controller and can open the menu (Select + Start, or F1).

Pi 5 expectations: up to PlayStation 1 runs perfectly; most N64 and Dreamcast is playable;
PS2/GameCube mostly too slow.

## 1.11 TV comfort

Ask Jake first (changes what happens at boot):

- Desktop auto-login so the Pi boots straight to the desktop:
  `sudo raspi-config nonint do_boot_behaviour B4` (B4 = desktop, auto-login).
  **Verify** after the next reboot: the TV shows the desktop with no login screen.
- Pinning Stremio, YouTube, YouTube Music, Spotify and RetroArch to the taskbar is easiest by
  Jake right-clicking them in the menu on the TV. Guide him.
- Note for later (phase 2.5): auto-login as `cliff` means anyone at the TV has an admin
  account. A separate limited `tv` user is safer once family use it.

## 1.12 Optional: phone as a remote (KDE Connect)

Only if Jake wants it. Explain the trade-off first: KDE Connect's touchpad/keyboard needs the
older X11 desktop instead of the default labwc (Wayland). Switching is usually fine but changes
how the desktop runs and needs a reboot.

Other remote options that need no changes: Raspberry Pi Connect in the phone's browser
(already working, a bit slow), a 2.4 GHz air-mouse with a USB dongle (most reliable), or the TV
remote over HDMI-CEC (basic, works in some apps).

If he says yes:
```bash
bash scripts/phase1/optional-kde-connect.sh
```
Then, with his OK, switch to X11 (`sudo raspi-config nonint do_wayland W1`) and reboot.
Jake installs "KDE Connect" from the Play Store on each Android phone (same Wi-Fi) and pairs.
**Verify:** `kdeconnect-cli -l` lists his phone as paired and reachable, and the phone's
Remote input moves the mouse on the TV. If X11 causes problems, switch back with
`sudo raspi-config nonint do_wayland W2` (W2 = labwc) and reboot.

## 1.13 TV Hub: home screen and phone remote

A small web app in `webui/` (Python standard library only, nothing to download). It gives:

- **On the TV:** a full-screen home screen with big tiles for each app. Arrow keys, an air-mouse
  or a game controller (D-pad + A) move around and open apps.
- **On Jake's phone or PC:** a remote page at `http://<pi-ip>:8080` to open and close apps on the
  TV, change the volume, and send a YouTube or Spotify link to play on the TV.

It can only start the fixed list of apps in `webui/server.py`; it never runs commands from the
browser. It answers only devices on the home network (or Tailscale later), and has no password,
so anyone on the home Wi-Fi can use the remote. Ask Jake first: this opens a page on the home
network.

```bash
bash scripts/phase1/60-tv-hub.sh
```
**Verify:** ends with `PASS: TV Hub running. Phone/PC: http://...`. Then Jake opens that address
on his phone and sees the remote (apps not yet installed show "Not installed yet").

The home screen on the TV needs Chromium or Brave, so do this after 1.5. Then, with Jake's OK
(it changes what appears at login):
```bash
bash scripts/phase1/60-tv-hub.sh --kiosk     # open the home screen at every login
```
**Verify** (Jake, on the TV): menu > Sound & Video > TV Home shows the tiles; a tile opens its
app; "Go to desktop" closes the home screen.

Handy: re-run `60-tv-hub.sh` after `git pull` to load new hub code. `--no-kiosk` stops it opening
at login; `--remove` uninstalls it. Logs: `journalctl --user -u tv-hub -n 50`. To try changes
without touching the TV: `TVHUB_DRYRUN=1 TVHUB_BIND=127.0.0.1 TVHUB_PORT=18080 python3 webui/server.py`.

Known limits (untested on the TV so far): YouTube and YouTube Music share one Brave, so closing
one closes both. If the TV volume says "Dummy Output", the TV is off or HDMI audio isn't detected.

## Phase 1 done when

All 1.x boxes in `PROGRESS.md` are ticked (1.12 may be marked "skipped by Jake").
Then tell Jake phase 1 is complete and ask whether to start phase 2.
