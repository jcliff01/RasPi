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

## Retro games

**Pair a Bluetooth controller:** put it in pairing mode (Xbox: hold the pair button; PS4/PS5: hold
Share + PS until the light flashes; 8BitDo: see its manual). On the TV, click the Bluetooth icon
at the top right > Add Device > pick the controller. USB controllers just plug in.

**Add your games:** ROMs go in the `ROMs` folder in the home folder, one subfolder per console
(`nes`, `snes`, `gba`, `megadrive`, `n64`, `psx` and so on). From Windows Command Prompt:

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
`http://192.168.1.x:8080` (on the PC, `http://redcell03:8080` also works). On Android, use
Chrome's menu > **Add to Home screen** to get a TV Remote icon. From there you can:

- tap an app to open it on the TV, or **Close** to close it
- **Close everything** to get back to the home screen
- change the volume
- paste a YouTube or Spotify link and tap **Play** to watch or listen on the TV
- tap **Show** next to **Pi health** to see CPU, memory, disk space, temperature, the busiest
  programs, who is signed in to the Pi (TV desktop, PuTTY/SSH) and which phones or PCs used the
  remote in the last 10 minutes. A yellow line means something needs a look (too hot, weak power
  supply, memory or SD card almost full).

Anyone on your home Wi-Fi can open the remote page, including Pi health (it only shows
information; nothing there can change the Pi).

## Other options

- **Phone as a remote:** KDE Connect (ask Claude, it's phase 1.12), Raspberry Pi Connect in your
  phone's browser, or a cheap 2.4 GHz air-mouse remote.
- **Stremio OS:** if you ever want the Pi to be only a Stremio box, there's an official Stremio OS
  image for the Pi 5 you can flash onto a second SD card and swap in.
