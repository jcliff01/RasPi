# Phase 2: Security baseline (Pi)

Start only after phase 1 is done **and Jake says go**. Several steps can lock Jake out if done
wrong, so follow the order exactly and never skip a "test first" step.

Before starting, remind Jake that if SSH ever breaks, he can still use a keyboard on the TV or
Raspberry Pi Connect in a browser.

## 2.1 Automatic security updates (safe)

```bash
sudo apt-get -y install unattended-upgrades
sudo dpkg-reconfigure -f noninteractive unattended-upgrades
```
**Verify:** `systemctl is-enabled unattended-upgrades` says `enabled`, and
`cat /etc/apt/apt.conf.d/20auto-upgrades` shows both lines set to `"1"`.
Brave and Flatpak apps are updated separately: suggest Jake let you run
`sudo apt-get update && sudo apt-get -y upgrade && sudo flatpak update -y` once a month.

## 2.2 SSH key login (test first, Jake does the PC side)

Jake makes a key on his Windows PC with **PuTTYgen** (comes with PuTTY):
1. Open PuTTYgen, click Generate, move the mouse, set a key passphrase, Save private key
   (`.ppk`) somewhere safe on the PC.
2. Copy the text in the box at the top ("Public key for pasting into OpenSSH") and paste it to
   you. **A public key is safe to share. Never accept the private key.**

Then on the Pi (idempotent: only adds the key if it's not already there):
```bash
install -d -m 700 ~/.ssh
KEY='<PASTE PUBLIC KEY HERE>'
grep -qxF "$KEY" ~/.ssh/authorized_keys 2>/dev/null || echo "$KEY" >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```
Jake sets PuTTY > Connection > SSH > Auth > Credentials > Private key file to the `.ppk`, saves
the session, and opens a **new** PuTTY window.
**Verify:** Jake logs in with the key (asked for the key passphrase, not the Pi password).
Keep his old window open until 2.3 is verified.

## 2.3 Turn off SSH passwords (only after 2.2 is verified, with Jake's OK)

```bash
sudo tee /etc/ssh/sshd_config.d/10-hardening.conf >/dev/null <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sudo sshd -t && sudo systemctl reload ssh
```
**Verify:** Jake opens yet another new PuTTY window with the key: works. `sudo sshd -T | grep
-E 'passwordauth|permitroot'` shows `no` for both. If key login fails, remove the file and reload
immediately (`sudo rm /etc/ssh/sshd_config.d/10-hardening.conf && sudo systemctl reload ssh`)
from the still-open window.

Note: Raspberry Pi Connect is separate from SSH and keeps working.

## 2.4 Firewall (with Jake's OK)

Allow SSH from the home network only, plus KDE Connect if it was set up in 1.12. First find the
home subnet:
```bash
ip -4 route | awk '/proto kernel/ {print $1; exit}'     # e.g. 192.168.1.0/24
```
Then (replace `<HOME_SUBNET>`):
```bash
sudo apt-get -y install ufw
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from <HOME_SUBNET> to any port 22 proto tcp
# Only if the TV Hub (1.13) is installed:
sudo ufw allow from <HOME_SUBNET> to any port 8080 proto tcp
# Only if KDE Connect is used:
sudo ufw allow from <HOME_SUBNET> to any port 1714:1764 proto tcp
sudo ufw allow from <HOME_SUBNET> to any port 1714:1764 proto udp
sudo ufw --force enable
```
**Verify:** `sudo ufw status verbose` shows the rules; Jake opens a new PuTTY window and logs in;
Stremio still streams. When Tailscale is added later (phase 3), SSH moves to the Tailscale
interface only.

## 2.5 Separate `tv` user (Jake decides)

The architecture plan recommends the TV running as a limited `tv` user with auto-login and no
sudo, so the family at the TV can't change the system. Trade-off for Jake: apps and sign-ins
(Stremio, YouTube, Spotify) must be set up again under that user, and Flatpak apps are shared
system-wide so they don't need reinstalling.

If he says yes, propose the exact commands (create user without sudo, copy the menu shortcuts
and `~/ROMs`, switch auto-login to `tv` in `/etc/lightdm/lightdm.conf` or via raspi-config),
show them to him, and run them only after his OK. Have Jake set the `tv` password himself.

## Phase 2 done when

2.1 to 2.4 ticked, 2.5 done or marked "skipped by Jake". Then tell Jake and show him the
decisions list in `docs/later-phases.md`.
