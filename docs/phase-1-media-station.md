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

Only if Jake wants it. Step 1.14 (the TV Remote page) now gives phones a touchpad and keyboard
without any of this, so suggest skipping 1.12. Explain the trade-off first: KDE Connect's touchpad/keyboard needs the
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
browser. It answers only devices on the home network (or Tailscale later). Each phone pairs once
with a 6-digit PIN that the hub makes on first start (in `~/.config/tv-hub/pin`, never in this
repo); the TV's home screen shows it at the bottom. Ask Jake first: this opens a page on the home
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

PIN: `bash scripts/phase1/60-tv-hub.sh --pin` shows it and how many phones are paired.
`--new-pin` makes a new one and unpairs every phone (use it if a guest learned the PIN or a phone
is lost). Don't write the PIN in this repo or in `PROGRESS.md`.

## 1.14 Phone remote: arrows, touchpad and typing

Turns the TV Hub page into a full remote for the family's Android phones. It adds a **Remote**
tab (arrow pad with OK, Back, Exit, Full screen, play/pause/next/previous, type text on the TV)
and a **Mouse** tab (slide to move the pointer, tap to click, two fingers to scroll or
right-click), plus a volume bar on every tab and Restart / Shut down buttons (with a "Are you
sure?" box) on the Apps tab. No app store or APK: it's the same web page, saved to each phone's
home screen.

How it presses keys: the default desktop (labwc, Wayland) accepts a "virtual keyboard" and
"virtual mouse" from programs. Keys and text go through `webui/vkbd.py`, a small built-in virtual
keyboard that sends a normal US layout and real key codes, like a USB keyboard. (`wtype` was used
at first, but it invents key codes, so Chromium-based apps such as Brave, Spotify and the TV home
screen misread typed text: Dec 11 fix. It stays installed as a fallback.) `wlrctl` moves the mouse.
`playerctl` sends play/pause to whatever is playing in Brave or Chromium. These three come from
the normal Raspberry Pi OS apt repo and are small. Nothing changes the desktop, users, groups or
permissions; no switch to X11 is needed. (If Jake ever did switch to X11 for 1.12, the script
installs `xdotool` instead.)

Safety, explain to Jake in one sentence before running: the remote can now type on the TV, which
is as powerful as a keyboard plugged into the Pi, so only phones that entered the PIN can use any
button, and five wrong PINs lock pairing for 10 minutes.

Needs 1.13 done and the desktop showing on the TV (the script checks both). Takes a minute.
```bash
bash scripts/phase1/70-phone-remote.sh
```
**Verify:** ends with `PASS: Phone remote ready. On a phone on the home Wi-Fi: http://... PIN: ...`
(the script itself presses Shift and nudges the mouse one pixel, which proves the desktop accepts
them). Then Jake, on his phone (numbered steps for him):
1. Open Chrome and go to the address shown (e.g. `http://192.168.1.x:8080`).
2. Type the PIN from the bottom of the TV home screen (or the one Claude tells him) and his name.
3. Remote tab: press ▶ and OK; the TV reacts. Mouse tab: the pointer moves on the TV. Keyboard tab: type a word into a search box on the TV.
4. Chrome menu (⋮) > **Add to Home screen** > Add. A "TV Remote" icon appears.
Ask him to confirm each works, then tick 1.14. Each family phone repeats steps 1, 2 and 4.

If a test press fails: check `echo $XDG_RUNTIME_DIR; ls /run/user/$(id -u)/` shows `wayland-0`
(or `wayland-1`), that Jake sees the desktop on the TV, and `journalctl --user -u tv-hub -n 30`.
Don't switch to X11 to fix it without asking Jake.

**Sofa mode** (Apps tab: Normal / Big / Bigger, or `python3 webui/tvctl.py sofa big`): makes
everything on the TV bigger, not only the home screen: desktop, menus, Brave, Stremio, RetroArch.
It changes the screen's scale with `wlr-randr` (the tool Raspberry Pi OS's Screen Configuration
uses; 70-phone-remote.sh installs it if missing). Big makes a 1080p screen act like 1280 wide
(scale 1.5), Bigger like 960 wide (scale 2); a 4K TV gets the same look. The choice is saved in
`~/.config/tv-hub/sofa.json` and the hub puts it back within 5 seconds after a reboot, TV re-plug
or desktop restart (only when the screen has gone back to its normal size, so a size Jake picks by
hand in Raspberry Pi's Screen Configuration is left alone). Normal puts back the scale the screen
had before. After every size change, whoever made it (sofa mode, or Screen Configuration), the hub
fits the open windows to the new screen (`webui/windows.py`, the standard "foreign toplevel"
protocol): ordinary windows are maximized, maximized ones are re-maximized, full-screen ones are
left alone (the desktop resizes those itself, and touching them would take a YouTube video out of
full screen). The TV home screen reads the real screen scale from the hub (`sofa.factor` in
`/api/status`) and shrinks itself if anything wouldn't fit, so its buttons never end up off screen. It never edits the desktop's
saved display settings (kanshi), so if it ever misbehaves, tapping Normal or
`wlr-randr --output HDMI-A-1 --scale 1` undoes it at once. Apps that run through XWayland (older
ones) grow too, but look a little softer.

Known limits: the page is plain `http` on the home network, so Chrome opens the home-screen icon
in a normal tab (with the address bar) rather than as a full app; that's fine. Keys go to
whichever window is in front on the TV. Stremio's own "back" is Exit (Esc); in YouTube, Back goes
to the previous page. The power buttons use `systemctl`, falling back to `cliff`'s passwordless
sudo. Touchpad speed has a slider; if scrolling feels too fast or slow, change `steps * 15` in
`action_pointer` in `webui/server.py`.

## 1.15 Phone app with voice (Talk to Claude)

Turns the remote into an installable phone app with a **Talk** tab: push-to-talk on the phone,
the words go to Claude Code on this Pi, and the reply shows on the phone and is read aloud.
Claude can control the TV (open apps, volume, keys, typing, YouTube searches) and search the web.

How it fits together (explain to Jake in two sentences before running):
- **https at home:** Chrome only allows the microphone and app install on https. The hub now
  answers https *and* http on the same port 8080 (so the firewall needs no change). The Pi makes
  its own certificate authority once, limited by "name constraints" to private home addresses and
  the Pi's names, so even a stolen copy can't fake real websites. Files: `~/.config/tv-hub/tls/`
  (owner-only; never commit them). The TV's home screen keeps using plain http on localhost.
- **Voice:** the phone turns speech into text (Android's speech recognition) and speaks replies;
  the Pi only sees text. `webui/assistant.py` runs `claude -p` as cliff in
  `~/.config/tv-hub/assistant` with `--setting-sources project --strict-mcp-config` and
  `--allowedTools` limited to `python3 <repo>/webui/tvctl.py ...` and WebSearch. Anything else is
  refused automatically (print mode can't ask permission). No API key is stored anywhere; it uses
  the Pi's Claude Code sign-in, so it counts toward Jake's Claude usage. Model: `sonnet` (set
  `TVHUB_CLAUDE_MODEL` in the service to change). One question at a time; each phone keeps its
  own conversation for 30 minutes.
- **Home only:** the hub already refuses anything outside the home network. The app keeps a copy
  of its page on the phone, so away from home it opens and says "Not at home" instead of an error.

Needs 1.13 and 1.14 done, and Claude Code signed in on the Pi. `openssl` comes with Raspberry Pi
OS (the script installs it if missing).
```bash
bash scripts/phase1/80-phone-app.sh
```
**Verify:** ends with `PASS: Phone app ready. On each phone, at home: open http://.../setup ...`.
The script checks https with the Pi's certificate, that the TV's http page still works, that
`tvctl.py` reaches the hub, and asks Claude one test question. Then guide Jake (numbered steps;
the setup page shows the same):
1. On his phone, in Chrome: `http://<pi-ip>:8080/setup` > **Download certificate**.
2. Settings > search **CA certificate** > Install anyway > pick `redcell03-tv-remote.crt`.
3. Back in Chrome: **Open the secure remote**, enter the PIN if asked, ⋮ > **Install app**.
4. Open the new **TV Remote** icon > **Talk** > tap the mic, allow it, say "Turn the volume up".
Tick 1.15 when the TV reacts and the reply is spoken. Each family phone repeats steps 1 to 3.

If the Pi's address changes, the hub makes a new certificate by itself within 10 minutes (old
addresses keep working); phones don't need to reinstall anything, but the app's saved address
changes, so suggest Jake reserve the Pi's address in his router. To start over:
`rm -r ~/.config/tv-hub/tls` and re-run the script (then every phone reinstalls the certificate).
`TVHUB_HTTPS=0` in the service turns https off.

## 1.16 Claude on the phone, always on (Remote Control)

Keeps Claude Code on this Pi reachable from the **Claude app on Jake's phone** (Code tab) and from
claude.ai/code, all the time. Until now it only worked while a `claude remote-control` window was
open in PuTTY, so it dropped whenever PuTTY closed, the Wi-Fi blinked for more than ~10 minutes,
or the Pi restarted. This is separate from the Talk tab (1.15): Talk only controls the TV; this is
full Claude Code in `~/RasPi`, the same as in PuTTY.

How it works (explain to Jake in two sentences before running):
- A user service, `claude-remote`, runs `claude remote-control --spawn same-dir --capacity 2`
  in `~/RasPi` inside a private tmux session (`tmux -L claude-remote`). tmux gives Claude a real
  terminal without a PuTTY window. The service starts at boot; **linger** (one `sudo loginctl
  enable-linger cliff`) lets it start before anyone logs in.
- `scripts/claude-remote/run.sh` (copied to `~/.local/share/claude-remote/` so `git pull` can't
  change it mid-run) waits for the internet, then starts Claude, and starts it again whenever it
  exits. Claude itself reconnects after short Wi-Fi drops; after about 10 minutes offline it exits
  and the loop brings it back. Restarted within ~4 hours, the same chats come back on the phone.
  Quick repeated failures (signed out) back off to one try every 5 minutes.
- systemd restarts the whole service if it dies, and a timer (`claude-remote-check.timer`) checks
  every 5 minutes. Events (not conversations) go to `~/raspi-logs/claude-remote.log`, kept short.
- The TV Remote app gets a **Claude on your phone** card (Apps tab): shows whether it's on and
  has a **Restart Claude** button, so Jake can fix it from his phone without PuTTY.
- At most 2 phone sessions at once (4 GB RAM). Remote Control uses Jake's claude.ai sign-in;
  it doesn't work with API keys or `claude setup-token` tokens, and the script checks for them.

Installs `tmux` if missing (named here, so no extra OK needed). Needs Claude Code signed in.
```bash
bash scripts/phase1/90-claude-remote.sh
```
**First run only:** Claude asks `Enable Remote Control? (y/n)` (and possibly whether to trust
`~/RasPi`) inside the tmux session. The script stops and prints these steps for Jake:
1. In PuTTY: `tmux -L claude-remote attach`
2. Press **y**, then Enter (for each question).
3. Press **Ctrl+B**, then **D**, to leave it running. Then re-run the script.

**Verify:** ends with `PASS: Claude remote is on and starts at boot.` Then ask Jake to open the
Claude app > **Code** and check that `redcell03` is there with a green dot and answers a message.
Tick 1.16 when it does. At the next reboot Jake approves, check it comes back by itself.

**If you (Claude) are running inside this service** (Jake is talking to you from his phone), the
script won't restart or stop the service, since that would cut off this conversation. New files
are copied and load at the next restart: ask Jake to tap **Restart Claude** in the TV Remote app
or run the `--restart` command in PuTTY. Never `systemctl --user restart claude-remote` yourself
in that case.

Useful commands: `--status` (state and last events), `--restart`, `--stop` (off, also at boot),
`--start`, `--remove`. To watch Claude's screen: `tmux -L claude-remote attach`, leave with
Ctrl+B then D (never Ctrl+C there: that stops Claude, and the service starts it again).
If it keeps dropping even with good Wi-Fi, check Wi-Fi power saving with `iw wlan0 get power_save`
and tell Jake; turning it off is a Wi-Fi setting, so ask him first.

## 1.17 TV control panel (Menu tab over every app)

Jake asked for more than Brave's lone round **X** (that X is Brave's own "exit full screen"
button, which Chromium shows when the mouse touches the top of a full-screen window; it isn't
ours and can't be changed). This adds a small see-through **☰ Menu** tab with the time that
floats over everything on the TV: Stremio, YouTube, games, the desktop. Clicking it drops down a
big panel:

- What's playing (title, artist and app, from any app that reports it: YouTube, YouTube Music,
  Spotify; for Stremio and games it says which app is open), which apps are open, volume, Wi-Fi
  name and signal, the Pi's temperature and free memory, the phone remote's address, the time.
- Buttons: rewind / play-pause / forward, previous / next, volume − / + / mute; Back, Esc,
  Full screen (F11), Switch app, TV Home; open Stremio, YouTube, YT Music, Spotify, Games (green
  border = already open); close each open app or all; writing size Normal / Big / Bigger.
- **Move** handle (and the tab itself) can be dragged anywhere; the spot is remembered in
  `~/.config/tv-hub/panel.json`. It folds back into the tab after 30 seconds, or with **Hide**.
- It never takes the keyboard, so its key buttons (and the phone remote) act on the app
  underneath. Every button calls the TV Hub on localhost, the same fixed actions as the phone.
- Sofa mode: it grows with the screen like every app, and shrinks its own writing if the open
  panel wouldn't fit.

How (explain to Jake in one sentence): `webui/panel.py` is a small GTK program on the desktop's
top "layer" (gtk-layer-shell, which labwc supports), run by the user service `tv-panel`. Packages
from the Raspberry Pi OS apt repo, usually already installed with the desktop: `python3-gi`,
`gir1.2-gtk-3.0`, `gir1.2-gtklayershell-0.1`. Needs 1.13 and 1.14 done and the desktop showing
on the TV. The script also restarts the TV Hub to load the sofa mode fixes.
```bash
bash scripts/phase1/95-tv-panel.sh
```
**Verify:** ends with `PASS: TV control panel running: ...`. Then Jake, on the TV (numbered steps):
1. Look at the top right corner: a small **☰ Menu** tab with the time.
2. Click it (mouse, or the phone's Mouse tab): the panel opens. Press **Volume +**: the TV gets louder.
3. Drag **Move** (or the closed tab) to another spot; it stays there.
4. Open YouTube from the panel, play a video, press **Play / Pause** in the panel.
Tick 1.17 when he confirms. Logs: `journalctl --user -u tv-panel -n 30`. Turn it off:
`bash scripts/phase1/95-tv-panel.sh --remove`. `pkill -USR1 -f webui/panel.py` opens or closes it.

## Phase 1 done when

All 1.x boxes in `PROGRESS.md` are ticked (1.12 may be marked "skipped by Jake").
Then tell Jake phase 1 is complete and ask whether to start phase 2.
