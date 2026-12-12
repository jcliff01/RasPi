# Using redcell03 on the TV (for Jake)

## Where the apps are

Click the Raspberry menu at the top left of the screen:

- **Sound & Video:** Stremio, YouTube Music, YouTube, Spotify (web)
- **Games:** RetroArch
- **Internet:** Brave

**Stremio:** sign in (or create a free account), then add addons from the puzzle icon. Addons you
add on your phone's Stremio app show up on the Pi when you use the same account. In Settings,
set the streaming cache small so the SD card doesn't fill up.

**YouTube / YouTube Music:** these open in Brave, which blocks the ads. Sign in once and it
remembers you. If ads start showing up, ask Claude to update Brave.

**Spotify:** runs in Chromium instead of Brave, because Brave on the Pi can't play Spotify's
protected audio. Sign in once.

## The Menu tab on the TV

A small see-through **☰ Menu** tab with the time sits at the top right of the TV, on top of every
app. Click it to open the TV's control panel: what's playing, the time, volume, Wi-Fi, and big
buttons for play/pause, volume, back, full screen, opening and closing apps, the TV home screen
and the writing size (sofa mode). Drag **Move** (or the tab itself) to put it wherever it's out
of the way; it remembers the spot. It folds itself away after 30 seconds, or press **Hide**.
The round blue **X** that appears when the mouse touches the top of a full-screen YouTube window
is Brave's own "leave full screen" button; you can ignore it and use the Menu tab instead.

## Retro games

**Pair a Bluetooth controller:** put it in pairing mode (Xbox: hold the pair button; PS4/PS5: hold
Share + PS until the light flashes; 8BitDo: see its manual). On the TV, click the Bluetooth icon
at the top right > Add Device > pick the controller. USB controllers just plug in.

**Add your games:** the easiest way is the **Games** tab of the TV remote (see TV Hub below): pick
the console, choose the files on your phone or PC, tap **Upload**. Games go into the `ROMs`
folder in the home folder, one subfolder per console (`nes`, `snes`, `gba`, `megadrive`, `n64`,
`psx` and so on). For lots of games at once, from Windows Command Prompt:

```
pscp -r C:\path\to\snes\* cliff@redcell03:ROMs/snes/
```

Or use **WinSCP** (free, drag and drop) to connect to `redcell03` as `cliff`. Only use games you
own.

**First time in RetroArch:**
1. Online Updater > Core Downloader: download the systems you want, e.g. *Nintendo - SNES
   (Snes9x)*, *Nintendo - NES (Nestopia)*, *Nintendo - Game Boy Advance (mGBA)*, *Sega - Genesis
   (Genesis Plus GX)*, *Sony - PlayStation (PCSX ReARMed)*, *Nintendo - 64 (Mupen64Plus-Next)*.
2. Online Updater > Update Core Info Files, then Update Databases.
3. Import Content > Scan Directory > open `/home/cliff/ROMs` > Scan This Directory.
4. To leave a game: press Select + Start together (or F1 on a keyboard) for the menu.

On a Pi 5, everything up to PlayStation 1 runs perfectly; most N64 and Dreamcast is playable;
PS2 and GameCube are mostly too slow.

## TV Hub: home screen and phone remote

**On the TV:** menu > Sound & Video > **TV Home** (or it opens by itself at login, if you chose
that). Move with the arrow keys, an air-mouse, or a controller's D-pad; press Enter or A to open
an app. **Go to desktop** closes the home screen.

**On your phone or PC:** open the address shown at the bottom of the TV home screen, e.g.
`http://192.168.1.x:8080` (on the PC, `http://redcell03:8080` also works). The first time, type the
**PIN** shown next to it on the TV and your name. The PIN changes every day at 4 AM, but a phone
only needs it once: after that it stays set up. To add another phone, use today's PIN from the TV
home screen or from a phone that's already set up (Apps tab, **Phone PIN**). On Android, use Chrome's menu (⋮) >
**Add to Home screen** to get a TV Remote icon. Better: tap **Set up the app** at the top of the
Apps tab once (see "The TV Remote app" below) to get a real app with a microphone. The remote has
six tabs:

- **Apps:** tap an app to open it on the TV, or **Close** to close it. **Close everything** gets you
  back to the home screen. Paste a YouTube or Spotify link and tap **Play**. **Sofa mode** makes
  all the writing on the TV bigger, in every app and on the desktop: tap **Big** or **Bigger**,
  and **Normal** to go back (it stays on after a restart). **Restart** and
  **Shut down** the Pi are at the bottom (they ask first). Tap **Show** next to **Pi health** to see
  CPU, memory, disk space, temperature, the busiest programs, who is signed in to the Pi (TV
  desktop, PuTTY/SSH) and which phones or PCs used the remote in the last 10 minutes. A yellow
  line means something needs a look (too hot, weak power supply, memory or SD card almost full).
- **Talk:** talk to Claude on the Pi. Tap the big microphone and speak (it stops when you pause),
  or hold it while you talk and let go when you're done. You can also type. Claude answers on the
  screen and out loud (switch **Read replies aloud** off for quiet), and can do things on the TV:
  "Play relaxing piano music on YouTube", "Turn the volume down", "Open Stremio", "What's the
  weather tomorrow?". Simple ones like "pause", "louder", "next" or "open YouTube" happen
  instantly; anything else takes Claude a few seconds. **New chat** starts over. Claude here can
  only control the TV and search the web; for changes to the Pi itself, use Claude in PuTTY or in
  the Claude app (see "Claude on your phone" below).
- **Remote:** arrows and **OK** to move around, **Back**, **Exit (Esc)** to leave a video or full
  screen, ⏯ play/pause, and **Type on the TV**: tap a search box on the TV first, then type a word
  on your phone and tap **Send**. Hold an arrow to keep moving.
- **Keyboard:** tap the box and type: every letter goes straight to the TV, into whatever is
  selected there (a search box, for example). Delete and Enter work like on a real keyboard.
  **Dictate:** tap the microphone and speak; what you say is typed on the TV (tick "Press Enter
  after each sentence" to search straight away). It keeps listening until you tap again, leave
  the tab, or stay quiet for 30 seconds. Dictation needs the one-time app setup; without it, the
  🎤 on your phone's own keyboard in the typing box does the same. Below are special keys (Esc,
  Tab, arrows, Home/End, F1 for the RetroArch menu, F5 reload, F11 full screen) and shortcuts
  (select all, copy, paste, undo, find, address bar, switch app).
- **Mouse:** the outlined blue **Mouse pad**. Slide a finger to move the pointer, tap to click,
  two fingers up/down to scroll, two-finger tap to right-click. A glow shows where your finger is,
  and a word at the bottom says what happened (Click, Scrolling down). If the phone notices
  something that could be easier (scrolling with one finger, long presses that don't click,
  lots of sliding), a tip appears above the pad; **Got it** hides it for good. Tips are worked out
  on the phone only; nothing about how you use it is sent anywhere.
- **Games:** add and remove RetroArch games. Pick the console, tap **Choose files** (you can pick
  several), then **Upload** and watch the bar. Each console only takes its own file types (for
  example `.nes` or `.zip` for NES); a game that's already there isn't replaced (delete it first);
  and uploads stop if the SD card would drop below 3 GB free. Files up to 1.5 GB (a PlayStation
  disc). The list shows the games on the Pi, with **Delete** next to each. BIOS files picked
  under **BIOS files** are also copied to where RetroArch looks for them. After adding games, in
  RetroArch: Import Content > Scan Directory > `ROMs`. Tip: `http://192.168.1.x:8080/#games`
  opens this tab directly.

The volume bar is at the bottom of every tab.

Only phones that entered the PIN can use the remote. If a visitor learned it, or a phone is lost,
ask Claude to "make a new TV remote PIN": every phone then has to enter the new one.

**PIN off for testing:** the **Phone PIN** switch on the Apps tab turns the PIN off, so any phone
or PC on the home Wi-Fi can use the remote without pairing. A yellow line at the top says so, and
it turns itself back on after 24 hours. From PuTTY: `bash ~/RasPi/scripts/phase1/60-tv-hub.sh --pin-off`
or `--pin-on`. Devices outside the home network can never use the remote, PIN or not.

## The TV Remote app (microphone, home-screen app)

Phones only allow the microphone, and a real app, on a secure (https) connection. The Pi makes
its own certificate for that, and each phone needs to trust it once. At home on the Wi-Fi:

1. Open the remote in Chrome and tap **Set up the app** at the top of the Apps tab (or go to
   `http://192.168.1.x:8080/setup`).
2. Tap **Download certificate**.
3. Open the phone's **Settings**, search for **CA certificate**, tap it, tap **Install anyway**,
   unlock the phone, and pick the downloaded `redcell03-tv-remote.crt`.
4. Back in Chrome the setup page says **Installed**. Tap **Open the secure remote**, enter the PIN
   if asked, then Chrome menu (⋮) > **Install app**. Use the **TV Remote** icon from now on.
5. The first time you tap the microphone, Chrome asks to use it: tap **Allow**.

The certificate can only vouch for devices on a home network (addresses like 192.168.x.x and
names ending in .local), so it can't be misused to fake other websites. To undo: Settings >
search **User credentials** > remove it.

Away from home, the app opens and says **Not at home** (or "You're on mobile data"). It only works
on the home Wi-Fi. If the Pi gets a new address from the router, the app needs its new address;
asking the router to always give the Pi the same address (a "DHCP reservation") avoids that.

Speech-to-text happens on your phone (Android's own voice typing, which uses Google); only the
text goes to the Pi. Claude's answers use Jake's Claude account, like Claude in PuTTY does.

## Claude on your phone (Claude app, Code tab)

You can talk to the full Claude on the Pi (the same one as in PuTTY) from the **Claude app** on
your phone: open it, tap **Code**, and pick **redcell03**. It starts by itself when the Pi turns
on and comes back by itself after Wi-Fi drops, so you don't need PuTTY open.

If redcell03 is missing or grey in the app:
1. Wait a minute: after a Wi-Fi drop or a restart it comes back by itself.
2. Still missing? Open the **TV Remote** app > **Apps** > **Claude on your phone** > **Restart
   Claude**, and wait 30 seconds. The card also says what's wrong (for example "needs signing in").
3. Still not working? In PuTTY type `bash ~/RasPi/scripts/phase1/90-claude-remote.sh --status`
   and show Claude what it says.

## Other options

- **Other remotes:** a cheap 2.4 GHz air-mouse remote, Raspberry Pi Connect in your phone's
  browser, or KDE Connect (ask Claude, it's phase 1.12; the TV Remote page does the same without it).
- **Stremio OS:** if you ever want the Pi to be only a Stremio box, there's an official Stremio OS
  image for the Pi 5 you can flash onto a second SD card and swap in.
