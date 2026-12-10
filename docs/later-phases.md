# Later phases: family home server (PLANS ONLY)

**Claude: do not run anything in this file yet.** Each phase lists decisions Jake must make.
When Jake wants to start a phase: ask its questions, record his answers (no secrets, no account
names) under "Decisions from Jake" in `PROGRESS.md`, write a concrete step list with Verify
checks for his approval, add it to this repo as `docs/phase-N-<name>.md`, and only then begin.

Source: Jake's [architecture plan](https://claude.ai/artifact/8W1DtPHwcyzFpweKytGq8o).

## The one rule

The home Pi opens **no ports to the internet**. All devices join a private VPN (Tailscale). The
existing US Linux VPS is the **only** public-facing machine. Camera, backups and SSH stay private
forever. Never set up port forwarding on the home router.

## Hardware reality check (raise this before phase 4)

One 4 GB Pi on a 32 GB SD card can't comfortably play video, record a camera and serve backups at
once. Before backups or the camera, recommend: boot from a USB SSD (or NVMe HAT on the Pi 5)
instead of the SD card, a separate USB hard drive for backups, and a small UPS. If the camera
grows into smart detection, a second Pi.

**Decisions:** buy an SSD/NVMe? Which backup drive and size (2 to 3 times today's data)? UPS?

---

## Phase 3: Private network (Tailscale) and domain

- Tailscale (free Personal plan, up to 6 users) on the Pi, the VPS and Jake's phone/PC.
- Tailscale access rules: family reach the TV/backup services; only Jake reaches SSH, camera
  admin and any agent.
- Then restrict Pi SSH to the Tailscale interface (update the phase 2.4 firewall).
- Buy a domain at a reputable registrar with 2FA and registrar lock. Public DNS has an A record
  for the VPS only; the home IP never appears in DNS.

**Decisions:** Tailscale (recommended) or self-hosted Headscale/WireGuard on the VPS? Which domain
name and registrar? Who besides Jake joins the VPN, and when?
**Secrets handling:** Jake logs in to Tailscale himself via the login URL `tailscale up` prints.
Never store auth keys in this repo.
**Out of scope for the Pi's Claude:** configuring the VPS. Claude on the Pi doesn't log in to the
VPS unless Jake explicitly sets that up; give him the steps instead.

## Phase 4: Encrypted offline backups (Jake first)

- USB drive encrypted with LUKS, plus encrypted backups inside it with restic (command line) or
  Kopia (has a desktop app).
- Drive mounted only during the backup, then unmounted; unplugged weekly or on a switchable hub.
- Jake's PC and phone photos back up to the Pi over the VPN, then to the USB drive.
- A second encrypted copy off-site (the VPS or a cloud bucket).
- Test a restore before calling it done, and every few months after.

**Decisions:** restic or Kopia? What gets backed up and how much data? Off-site target? Where do
the LUKS passphrase and backup passwords live (password manager plus a printed copy)?
**Destructive:** formatting/encrypting the drive wipes it. Confirm the exact device (`lsblk`)
with Jake twice; Jake types the passphrase himself. Never write keys to disk or this repo.

## Phase 5: Email on Jake's domain

Use a **hosted** provider on the domain (e.g. Fastmail, Proton Mail, Migadu, Google Workspace,
iCloud+). Don't run a mail server on the Pi (home ISPs block port 25; residential IPs are
blocklisted). Set SPF, DKIM and DMARC. The Pi and VPS send alert emails through the provider's
SMTP on port 587.

**Decisions:** which provider? Which family addresses?
**For the Pi's Claude:** only the alert-email client (e.g. msmtp) on the Pi, with the SMTP app
password typed by Jake into a root-only file outside this repo.

## Phase 6: Monitoring

Uptime Kuma on the VPS checks the Pi over Tailscale and sends phone alerts (e.g. ntfy) when the
Pi or a backup is down. On the Pi: alerts for low disk space and failed backup jobs.

**Decisions:** ntfy, email, or both for alerts?

## Phase 7: Camera

View only over the VPN; never a public link or the maker's cloud. Record to the SSD/USB drive,
never the SD card, with a retention limit (e.g. 7 days). Wi-Fi IP cameras go on a guest/IoT
network.

| Goal | Software | Load |
|---|---|---|
| Live view | MediaMTX or motionEye | Light |
| Recording + motion alerts | motionEye | Moderate, needs disk |
| Smart detection (people, cars) | Frigate + Hailo accelerator | Heavy; likely a second Pi |

**Decisions:** USB webcam, Pi Camera or IP camera? Live view only, or recording? Who may view it?
Household and guests must be told about cameras; audio recording and filming neighbours or the
street have legal limits in many US states.

## Phase 8: Family onboarding

Invite family to Tailscale, give each their own backup repository and password (e.g. restic REST
server in append-only mode so nobody can read or delete another's backups), and write a one-page
recovery runbook (how to restore, where keys are kept, who to call). Optional: a family launcher
page (big tiles for Stremio, YouTube, Music, Camera, Backup status) shown in Brave kiosk mode.

**Decisions:** who joins, whose backups Jake holds, who sees the camera.

## Phase 9: AI agents (optional)

- **Claude Code** (this): supervised admin helper, run by Jake over SSH under his own user, approval
  prompts on, no unattended root.
- **OpenClaw:** only on the VPS, inside a Docker container or separate VM, never on this Pi. It has a
  serious security record (CVE-2026-25253; exposed instances; malicious community skills). If used:
  latest version, gateway reachable only over Tailscale, no third-party skills without reading
  them, human approval for deletes and outgoing messages, API spending limit, its own
  low-privilege keys.
- Neither agent ever holds the backup passwords, LUKS key or registrar login.

**Decisions:** use OpenClaw at all? Nothing else in this plan depends on it.

## Also worth doing (any time)

- Password manager for the family (Bitwarden or self-hosted Vaultwarden); 2FA on registrar,
  email, Tailscale and the VPS host.
- Router: change admin password, update firmware, turn off UPnP, guest network for smart devices.
- Network-wide ad blocking (AdGuard Home or Pi-hole) on the Pi. It doesn't block YouTube ads;
  Brave still does that.
- Ethernet to the Pi instead of Wi-Fi if possible: the most common cause of buffering.

## Open questions for Jake (from the plan)

- What does the VPS run (OS, RAM, disk), and who hosts it?
- How much data is backed up today, and how many family members will join?
- What camera, and live view only or recording?
- Domain name in mind? Email provider?
