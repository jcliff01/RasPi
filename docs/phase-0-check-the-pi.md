# Phase 0: Check the Pi (every session)

Read-only. Run this first in every session, before touching anything.

```bash
cd "$(git rev-parse --show-toplevel)"
git pull --ff-only
bash scripts/phase0-check.sh
```

**Verify:** the script ends with `PASS: Phase 0 check passed`.

## If something fails

| Failure | What it means | What to do |
|---|---|---|
| Board is not a Pi 5 / OS not arm64 | Wrong card or wrong image | Stop. Tell Jake. Needs reflashing with Raspberry Pi OS (64-bit) in Raspberry Pi Imager. |
| No desktop found | The "Lite" image was flashed | Stop. Phase 1 needs the desktop image. Tell Jake; reflash. |
| sudo needs a password | The Imager user doesn't have passwordless sudo | Ask Jake to run `sudo -v` in his own PuTTY window, or give him the commands to run. Don't edit sudoers without his OK. |
| No internet | Wi-Fi down | Ask Jake to check the router. `nmcli device status` shows the Wi-Fi state. Don't change Wi-Fi settings yourself. |
| Free space low | SD card filling up | `du -sh ~/.cache ~/.var/app/*/cache 2>/dev/null`; offer to clear caches (with Jake's OK). |
| Throttling flags set (`throttled` not `0x0`) | Weak power supply or overheating | Tell Jake: use the official 27 W USB-C supply and a case with a fan. Not a blocker, but streams may stutter. |

## Also at the start of each session

1. Read `PROGRESS.md` and find the first unticked item.
2. Tell Jake in one line where things stand and what's next, e.g.
   "Brave and Stremio are in. Next I'll install RetroArch, about 5 minutes. OK?"
