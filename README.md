# RasPi: redcell03 build plan

This repo is the instruction book for Jake's Raspberry Pi 5 (`redcell03`). Claude Code runs on
the Pi itself, reads these files, and builds the Pi step by step, checking each step and asking
you before anything risky.

**Phase 1 (now):** a TV media station with Stremio, YouTube and YouTube Music in Brave (ads
blocked), Spotify, RetroArch retro games, a TV home screen with a phone remote (TV Hub, in
`webui/`), and optionally KDE Connect.

**Later:** a family home server (private VPN, encrypted backups, camera, email on your own
domain). Those phases are written as plans with decisions for you to make; nothing runs until you
say so.

## How to start (Jake)

1. Open PuTTY and log in to `redcell03` as `cliff`.
2. Get this repo onto the Pi (first time only):
   ```
   git clone https://github.com/jcliff01/RasPi.git ~/RasPi
   ```
   If it asks for a login, use the GitHub access you already set up for Claude.
3. Start Claude in the repo:
   ```
   cd ~/RasPi
   claude
   ```
4. Type: **Read CLAUDE.md and continue the build.**

Claude checks the Pi, looks at `PROGRESS.md` to see where it left off, and carries on. You can
stop any time (type `/exit` or close PuTTY) and pick up later the same way. Before each new
session, run `git pull` in `~/RasPi` so the Pi has the latest instructions.

## What you will be asked to do yourself

Claude works over SSH and can't see or touch the TV, so a few things are yours:

- Sign in to Stremio, YouTube Music and Spotify on the TV (once).
- Put Bluetooth controllers in pairing mode.
- Copy game ROMs you own from your PC to the Pi.
- Approve anything risky: reboots, disk changes, SSH or firewall changes.
- Type passwords yourself. Passwords and keys never go into this repo.

## Files

| File | What it is |
|---|---|
| `CLAUDE.md` | Rules for Claude on the Pi |
| `PROGRESS.md` | Checklist of what's done, kept up to date by Claude |
| `docs/phase-0-check-the-pi.md` | Health check run every session |
| `docs/phase-1-media-station.md` | The media station build |
| `docs/phase-2-security-baseline.md` | Basic hardening, after phase 1 |
| `docs/later-phases.md` | Home server plan and your open decisions |
| `docs/using-the-tv.md` | How to use the apps, add games and pair controllers |
| `scripts/` | The install scripts Claude runs (`scripts/claude-remote/` keeps Claude reachable from the phone app, step 1.16) |
| `webui/` | TV Hub: the TV home screen, phone remote and voice app (steps 1.13 to 1.15), TV control panel (1.17) |

These scripts are new and haven't been run on real hardware yet, so expect Claude to fix a
thing or two along the way. That's normal; it records any fixes in `PROGRESS.md`.

Background reading: [architecture plan](https://claude.ai/artifact/8W1DtPHwcyzFpweKytGq8o) ·
[media center outline](https://claude.ai/artifact/C6EwwgffQABXoWL7J8RJMG)
