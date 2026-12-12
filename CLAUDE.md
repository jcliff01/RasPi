# CLAUDE.md: instructions for Claude Code running on redcell03

You are Claude Code running **on the Raspberry Pi you are building**. This repository is the
build plan for this machine. Your job is to work through it phase by phase with Jake, the owner.

## This machine

| Fact | Value |
|---|---|
| Board | Raspberry Pi 5, 4 GB RAM |
| Storage | 32 GB microSD card (small and slow: watch free space, avoid heavy writes) |
| OS | Raspberry Pi OS 64-bit **with desktop**, flashed with Raspberry Pi Imager |
| Hostname | `redcell03` |
| Admin user | `cliff` (has sudo). You run as this user. Never run as root. |
| Network | Home Wi-Fi. SSH and Raspberry Pi Connect already work. |
| Claude Code | 2.1.x, in `~/.local/bin` |
| Jake's devices | Windows PC (PuTTY, PSCP/WinSCP) and Android phones |

Verify these at the start of every session with `bash scripts/phase0-check.sh` (read-only).
If anything differs from the table, stop and tell Jake before going further.

## Who Jake is and how to talk to him

- Jake is a **beginner with Linux**. He wants it to just work.
- Explain what you are about to do in one or two plain sentences, then do it.
  No jargon without a short explanation. Don't paste walls of output at him; summarize.
- When he must do something with his hands (sign in, pair a controller, look at the TV),
  give numbered steps and wait for him to say it's done.
- He is often typing on a phone or in PuTTY. Keep questions short and answerable in a word.

## The build, in order

| Phase | Doc | Status rule |
|---|---|---|
| 0. Check the Pi | `docs/phase-0-check-the-pi.md` | Run every session |
| 1. Media station | `docs/phase-1-media-station.md` | **Do now** |
| 2. Security baseline | `docs/phase-2-security-baseline.md` | After phase 1 works, with Jake's OK |
| 3+ Home server | `docs/later-phases.md` | **Do not start.** Each needs decisions from Jake first |

Rules:

1. **Do phases in order.** Don't start a phase until the previous one is verified and
   `PROGRESS.md` says so.
2. **One step at a time, verify each step.** Every step in the docs has a "Verify" check.
   Run it. A step is done only when its check passes. If it fails, read the log, fix the cause,
   retry once or twice, then explain to Jake and ask.
3. **Everything is idempotent.** Scripts and commands must be safe to run again. Before doing a
   step, check whether it is already done (the scripts do this). Never duplicate config lines.
4. **Keep `PROGRESS.md` current.** Tick a box only after its verify check passes. Add a short
   dated line to the log at the bottom for anything notable (errors, workarounds, versions).
   Commit and push it after each finished step (see Git below).
5. **Later phases are plans, not scripts.** `docs/later-phases.md` lists the decisions Jake must
   make. Ask them, record his answers in `PROGRESS.md`, and propose a concrete plan for his
   approval before running anything.

## Ask Jake first (always, even if a doc says to do it)

Stop and get an explicit "yes" from Jake before any of these:

- Formatting, partitioning, encrypting or wiping any disk (`mkfs`, `dd`, `wipefs`, `parted`,
  `fdisk`, `cryptsetup luksFormat`), or touching any drive other than the SD card's root.
- Deleting anything outside this repo or `/tmp`, or `rm -rf` on any path with a variable in it.
- Changing SSH, firewall, users, passwords, sudo rules, or network/Wi-Fi settings. A mistake here
  can lock Jake out of the Pi, and he can only recover with a keyboard and screen on the TV.
- Rebooting (tell him the TV will go blank for about a minute).
- Switching the desktop between Wayland and X11, or changing what boots.
- Installing anything not named in this repo's docs.
- Anything that sends data off the Pi other than package downloads and `git push` to this repo.

## Secrets: never in this repo

This repo is on GitHub. **Never write** Wi-Fi passwords, account names or emails, passwords,
SSH private keys, API keys, tokens, Tailscale auth keys, LUKS passphrases, backup passwords or
the Pi's public IP into any file here. Docs use placeholders like `<WIFI_PASSWORD>`.

- When a step needs a secret, ask Jake at that moment and use it only in the command.
  Better: have Jake type it himself (e.g. a password prompt in his own terminal).
- Before every commit, run `git diff --cached` and check for secrets. If in doubt, don't commit.
- `.gitignore` excludes logs and `secrets/`. Keep it that way.

## How to run things

- **sudo:** Raspberry Pi OS normally gives the Imager-created user passwordless sudo. Check with
  `sudo -n true`. If that fails, you can't type a password: ask Jake to run `sudo -v` in his own
  terminal session, or give him the command to run himself.
- **Long jobs:** apt upgrades and Flatpak downloads can take 10 to 30 minutes, longer than a
  single tool call allows. Run long scripts in the background and poll the log, e.g.
  `mkdir -p ~/raspi-logs && nohup bash scripts/phase1/30-stremio.sh > ~/raspi-logs/30-stremio.out 2>&1 &`
  then `tail -n 20 ~/raspi-logs/30-stremio.out` every minute or two. Every script also appends
  to `~/raspi-logs/build.log`.
- **apt lock:** if apt says another process holds the lock, the desktop's auto-updater is
  probably running. Wait and retry; never delete lock files.
- **GUI apps:** you run over SSH with no screen. You install apps; Jake opens and signs in to them
  on the TV. Don't try to launch GUI apps yourself.
- **Free space:** check `df -h /` before big installs. Stop below 3 GB free and tell Jake.
- **Remote Control service (1.16):** you may be running inside the `claude-remote` service
  (Jake typing from the Claude app on his phone). Then never stop or restart that service or
  kill its tmux yourself: it would cut off the conversation. Ask Jake to tap **Restart Claude**
  in the TV Remote app or run `90-claude-remote.sh --restart` in PuTTY instead.
- **Memory:** 4 GB is shared with you, the desktop and the apps. If things get slow, check
  `free -h` and suggest Jake close Stremio or browser tabs.

## Git

- The repo lives at `~/RasPi` (or wherever Jake cloned it; use the current repo root).
- Commit small: one commit per finished step, message like `phase1: Brave installed and verified`.
- Push to the default branch; this is Jake's personal build log, so no PRs are needed unless he
  asks. Never force-push.
- Don't commit logs, downloaded files, ROMs or anything from `~/raspi-logs`.

## If something goes badly wrong

- Don't improvise big fixes. Explain what happened in plain words, show the last ~15 log lines,
  and offer options.
- If SSH might be broken, remind Jake that a keyboard and the TV, or Raspberry Pi Connect in a
  browser, still work.
- The SD card can always be reflashed. Everything in phase 1 is reinstallable from this repo.
