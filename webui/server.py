#!/usr/bin/env python3
"""TV Hub for redcell03: a home screen for the TV and a remote for phones and PCs.

  http://<pi>:8080/     the remote (phone or PC)
  http://<pi>:8080/tv   the home screen shown full screen on the TV
  The remote also has a read-only "Pi health" section (CPU, memory, disk, who is signed in).

Runs as a systemd user service (installed by scripts/phase1/60-tv-hub.sh) and uses
only the Python standard library. It can start and stop the fixed list of apps below,
change the volume, open YouTube or Spotify links, and (step 1.14) act as a remote:
arrow keys, OK, back, a touchpad, typing text, play/pause, and restart/shut down.
It never runs a command sent by a browser: every button maps to a fixed program here.
The Games tab uploads, lists and deletes RetroArch game files in ~/ROMs/<console>, only
with that console's file types, never replacing a file, keeping 3 GB of the SD card free.
Step 1.15: the same port also speaks https (with the Pi's own home-network certificate, see
tlsutil.py), so phones can install it as an app and use the microphone, and the Talk tab sends
what you say to Claude Code on the Pi (assistant.py), which can control the TV via tvctl.py.

Safety:
  - Answers only devices on the home network, the Pi itself, or Tailscale (100.64.0.0/10).
  - Answers only to the Pi's own names or an IP address (blocks DNS-rebinding tricks).
  - Every action needs the X-TV-Hub header, which other websites can't send (blocks
    a web page on your phone quietly pressing buttons here).
  - Each phone pairs once with a 6-digit PIN (kept in ~/.config/tv-hub/pin, never in the
    repo). The PIN changes every day at 4 AM; phones already paired stay paired. Today's PIN
    shows on the TV's home screen and on paired phones (Apps tab), for adding a new phone.
    Typing on the TV is as powerful as a keyboard, so unpaired devices can do nothing.
    For testing, the PIN can be switched off (remote: Apps tab; or `60-tv-hub.sh --pin-off`);
    it switches itself back on after 24 hours. Five wrong PINs lock pairing for 10 minutes. The TV's own home screen (localhost) needs
    no PIN. `60-tv-hub.sh --pin` shows the PIN; `--new-pin` changes it and unpairs all phones.

Settings (environment): TVHUB_PORT (8080), TVHUB_BIND (0.0.0.0),
TVHUB_HOSTS (extra host names, comma-separated), TVHUB_DRYRUN=1 (log actions, change nothing),
TVHUB_CONFIG (settings folder, default ~/.config/tv-hub).
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # our own modules (python3 -I skips this)
import assistant  # noqa: E402
import display  # noqa: E402
import tlsutil  # noqa: E402
import vkbd  # noqa: E402

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
PORT = int(os.environ.get("TVHUB_PORT", "8080"))
BIND = os.environ.get("TVHUB_BIND", "0.0.0.0")
DRY_RUN = os.environ.get("TVHUB_DRYRUN") == "1"
CONFIG = Path(os.environ.get("TVHUB_CONFIG") or Path.home() / ".config" / "tv-hub")
HUB_PROFILE = CONFIG / "browser"
PIN_FILE = CONFIG / "pin"
DEVICES_FILE = CONFIG / "devices.json"
PIN_OFF_FILE = CONFIG / "pin-off"   # holds the time the PIN switches itself back on
PIN_OFF_HOURS = 24
COOKIE = "tvhub"
COOKIE_AGE = 10 * 365 * 86400
MAX_DEVICES = 30
PIN_TRIES, PIN_LOCK_S = 5, 600
KIOSK_SCRIPT = HERE / "tv-kiosk.sh"
MAX_BODY = 4096
SINK = "@DEFAULT_AUDIO_SINK@"
ROMS = Path(os.environ.get("TVHUB_ROMS") or Path.home() / "ROMs")
RA_SYSTEM = Path.home() / ".var/app/org.libretro.RetroArch/config/retroarch/system"
MAX_UPLOAD = 1536 * 1024 * 1024     # 1.5 GB: big enough for a PlayStation disc image
KEEP_FREE = 3 * 1024 ** 3           # never fill the SD card below 3 GB free

# The only apps the hub can start. Order = order on screen.
APPS = [
    {"id": "stremio", "name": "Stremio", "blurb": "Movies and shows",
     "kind": "flatpak", "flatpak": "com.stremio.Stremio"},
    {"id": "youtube", "name": "YouTube", "blurb": "Videos, ads blocked",
     "kind": "brave", "url": "https://www.youtube.com/"},
    {"id": "ytmusic", "name": "YouTube Music", "blurb": "Music, ads blocked",
     "kind": "brave", "url": "https://music.youtube.com/"},
    {"id": "spotify", "name": "Spotify", "blurb": "Music",
     "kind": "chromium", "url": "https://open.spotify.com/"},
    {"id": "retroarch", "name": "RetroArch", "blurb": "Retro games",
     "kind": "flatpak", "flatpak": "org.libretro.RetroArch"},
]
APPS_BY_ID = {a["id"]: a for a in APPS}

# Links the remote may send to the TV, and the browser that opens them.
LINK_HOSTS = {
    "youtube.com": "brave", "www.youtube.com": "brave", "m.youtube.com": "brave",
    "music.youtube.com": "brave", "youtu.be": "brave",
    "open.spotify.com": "chromium",
}
BROWSERS = {"brave": ("brave-browser", "brave"), "chromium": ("chromium", "chromium-browser")}
BROWSER_EXES = {"brave": "brave", "chromium": "chromium", "chromium-browser": "chromium"}
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")

HOSTNAME = socket.gethostname().lower()
ALLOWED_HOSTS = {"localhost", HOSTNAME} | {
    f"{HOSTNAME}.{suffix}" for suffix in ("local", "lan", "home", "localdomain", "home.arpa")
} | {h.strip().lower() for h in os.environ.get("TVHUB_HOSTS", "").split(",") if h.strip()}

PAGES = {
    "/": ("remote.html", "text/html; charset=utf-8"),
    "/tv": ("tv.html", "text/html; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/setup": ("setup.html", "text/html; charset=utf-8"),
}
_tls_ctx = None   # set in main() when https works

_children: list[subprocess.Popen] = []
_lock = threading.Lock()
_cache: dict[str, tuple[float, object]] = {}


class HubError(Exception):
    """A problem to show the person in plain words."""


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, file=sys.stderr, flush=True)


def cached(key: str, ttl: float, fn):
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (now, value)
    return value


def gui_env() -> dict[str, str]:
    """Environment that lets apps open on the TV's desktop (Wayland, or X11 if switched)."""
    env = dict(os.environ)
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env["XDG_RUNTIME_DIR"] = runtime
    if not env.get("WAYLAND_DISPLAY"):
        sockets = sorted(p.name for p in Path(runtime).glob("wayland-[0-9]") if p.is_socket())
        if sockets:
            env["WAYLAND_DISPLAY"] = sockets[0]
    if not env.get("DISPLAY") and Path("/tmp/.X11-unix/X0").exists():
        env["DISPLAY"] = ":0"
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and Path(runtime, "bus").exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime}/bus"
    return env


def run(argv: list[str], timeout: float = 5) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=gui_env())
        return r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def spawn(argv: list[str]) -> None:
    log("start: " + " ".join(argv) + (" (dry run)" if DRY_RUN else ""))
    if DRY_RUN:
        return
    with _lock:
        _children[:] = [p for p in _children if p.poll() is None]  # reap finished ones
        _children.append(subprocess.Popen(
            argv, env=gui_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True))


def stop_pid(pid: int) -> None:
    log(f"stop: pid {pid}" + (" (dry run)" if DRY_RUN else ""))
    if not DRY_RUN:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


# ---------- what is installed and running ----------

def browser_path(kind: str) -> str | None:
    for name in BROWSERS[kind]:
        path = shutil.which(name)
        if path:
            return path
    return None


def flatpak_installed(app_id: str) -> bool:
    return bool(shutil.which("flatpak")) and run(["flatpak", "info", app_id])[0] == 0


def is_installed(app: dict) -> bool:
    if app["kind"] == "flatpak":
        return cached("installed:" + app["id"], 30, lambda: flatpak_installed(app["flatpak"]))
    return browser_path(app["kind"]) is not None


def browser_mains() -> list[tuple[int, str, bool]]:
    """Main browser processes (not helpers) of this user: (pid, kind, is_tv_home_screen)."""
    found = []
    uid = os.getuid()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        args = raw.split(b"\0")
        # Chromium rewrites its process title into one space-separated string, so take the
        # first word, not the whole first argument.
        exe = args[0].decode(errors="replace").split(" ", 1)[0]
        kind = BROWSER_EXES.get(os.path.basename(exe))
        if not kind:
            continue
        text = raw.decode(errors="replace")
        if "--type=" in text:  # renderer, GPU and other helper processes
            continue
        found.append((int(entry.name), kind, f"--user-data-dir={HUB_PROFILE}" in text))
    return found


def flatpaks_running() -> set[str]:
    if not shutil.which("flatpak"):
        return set()
    _, out = run(["flatpak", "ps", "--columns=application"])
    return {line.strip() for line in out.splitlines() if line.strip()}


# ---------- status ----------

def volume_state() -> dict:
    if not shutil.which("wpctl"):
        return {"available": False}
    code, out = run(["wpctl", "get-volume", SINK])
    parts = out.split()
    if code != 0 or len(parts) < 2:
        return {"available": False}
    try:
        level = float(parts[1])
    except ValueError:
        return {"available": False}
    _, info = run(["wpctl", "inspect", SINK])
    device, node = "", ""
    for line in info.splitlines():
        key, _, value = line.strip(" *").partition("=")
        if key.strip() == "node.description":
            device = value.strip().strip('"')
        elif key.strip() == "node.name":
            node = value.strip().strip('"')
    return {"available": True, "level": round(level, 2), "muted": "[MUTED]" in out,
            "device": device or "Unknown", "dummy": node == "auto_null" or device == "Dummy Output"}


def system_state() -> dict:
    state: dict = {}
    try:
        state["temp_c"] = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    state["disk_free_gb"] = round(shutil.disk_usage("/").free / 1e9, 1)
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                state["mem_free_mb"] = int(line.split()[1]) // 1024
        state["uptime_s"] = int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        pass
    return state


# ---------- diagnostics (CPU, memory, disk, who is using the Pi) ----------

_diag_lock = threading.Lock()
_cpu_prev: dict = {}          # last /proc sample: {"t", "total", "idle", "cores", "procs"}
_cpu_last: dict = {}          # last computed result
_visitors: dict[str, dict] = {}  # remote-page devices: ip -> {"device", "seen"}
VISITOR_WINDOW = 600          # "active" = used the remote in the last 10 minutes
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def note_visitor(ip: str, user_agent: str) -> None:
    ua = user_agent.lower()
    if ip.startswith("127.") or ip == "::1":
        device = "This Pi (TV screen)"
    elif "android" in ua:
        device = "Android phone" if "mobile" in ua else "Android tablet"
    elif "iphone" in ua or "ipad" in ua:
        device = "iPhone/iPad"
    elif "windows" in ua:
        device = "Windows PC"
    elif "mac os" in ua:
        device = "Mac"
    elif "linux" in ua:
        device = "Linux computer"
    else:
        device = "Unknown device"
    with _diag_lock:
        _visitors[ip] = {"device": device, "seen": time.time()}
        if len(_visitors) > 50:  # keep it small
            oldest = min(_visitors, key=lambda k: _visitors[k]["seen"])
            del _visitors[oldest]


def _read_cpu() -> dict:
    sample: dict = {"t": time.monotonic(), "cores": [], "procs": {}}
    for line in Path("/proc/stat").read_text().splitlines():
        if not line.startswith("cpu"):
            break
        name, *vals = line.split()
        nums = [int(v) for v in vals[:8]]
        total, idle = sum(nums), nums[3] + nums[4]  # idle + iowait
        if name == "cpu":
            sample["total"], sample["idle"] = total, idle
        else:
            sample["cores"].append((total, idle))
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "stat").read_text()
        except OSError:
            continue
        comm = raw[raw.find("(") + 1:raw.rfind(")")]
        rest = raw[raw.rfind(")") + 2:].split()
        try:
            ticks, mem = int(rest[11]) + int(rest[12]), int(rest[21]) * PAGE_SIZE
        except (IndexError, ValueError):
            continue
        try:  # PSS splits shared memory fairly (RSS would count Brave's shared pages 20 times)
            for line in (entry / "smaps_rollup").read_text().splitlines():
                if line.startswith("Pss:"):
                    mem = int(line.split()[1]) * 1024
                    break
        except (OSError, ValueError, IndexError):
            pass  # other users' programs: RSS is the best we can read
        sample["procs"][int(entry.name)] = (comm, ticks, mem)
    return sample


def _pct(busy: int, total: int) -> float:
    return round(100 * busy / total, 1) if total > 0 else 0.0


def cpu_state() -> dict:
    """CPU use since the last look (at most every 2 s), and the busiest programs, grouped by name."""
    global _cpu_prev, _cpu_last
    with _diag_lock:
        now = time.monotonic()
        if _cpu_last and now - _cpu_prev["t"] < 2:
            return _cpu_last
        if not _cpu_prev or now - _cpu_prev["t"] > 30:  # stale: measure a fresh half second
            _cpu_prev = _read_cpu()
            time.sleep(0.5)
        cur = _read_cpu()
        prev = _cpu_prev
        dt = cur["total"] - prev["total"]
        cores = [_pct((t - pt) - (i - pi), t - pt)
                 for (t, i), (pt, pi) in zip(cur["cores"], prev["cores"])]
        groups: dict[str, dict] = {}
        for pid, (comm, ticks, mem) in cur["procs"].items():
            old = prev["procs"].get(pid)
            busy = ticks - old[1] if old and old[0] == comm else 0
            g = groups.setdefault(comm, {"name": comm, "cpu": 0, "mem": 0, "count": 0})
            g["cpu"] += max(busy, 0)
            g["mem"] += mem
            g["count"] += 1
        top = sorted(groups.values(), key=lambda g: (g["cpu"], g["mem"]), reverse=True)[:6]
        top_mem = sorted(groups.values(), key=lambda g: g["mem"], reverse=True)[:6]
        fmt = lambda g: {"name": g["name"], "count": g["count"],
                         "cpu": _pct(g["cpu"], dt), "mem_mb": g["mem"] // 2**20}
        _cpu_prev = cur
        _cpu_last = {"percent": _pct(dt - (cur["idle"] - prev["idle"]), dt), "cores": cores,
                     "top_cpu": [fmt(g) for g in top], "top_mem": [fmt(g) for g in top_mem]}
        return _cpu_last


def throttle_state() -> dict:
    """Decode `vcgencmd get_throttled` into plain words (power supply and heat problems)."""
    if not shutil.which("vcgencmd"):
        return {}
    _, out = run(["vcgencmd", "get_throttled"])
    try:
        bits = int(out.strip().split("=")[1], 16)
    except (IndexError, ValueError):
        return {}
    now, ever = [], []
    for bit, text in ((0, "power supply too weak"), (1, "CPU speed capped"),
                      (2, "CPU slowed down"), (3, "running hot")):
        if bits & (1 << bit):
            now.append(text)
        if bits & (1 << (bit + 16)):
            ever.append(text)
    return {"now": now, "since_boot": ever}


def memory_state() -> dict:
    info = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        info[key] = int(value.split()[0]) * 1024
    total, avail = info.get("MemTotal", 0), info.get("MemAvailable", 0)
    swap_total, swap_free = info.get("SwapTotal", 0), info.get("SwapFree", 0)
    return {"total_mb": total // 2**20, "used_mb": (total - avail) // 2**20,
            "percent": _pct(total - avail, total),
            "swap_total_mb": swap_total // 2**20, "swap_used_mb": (swap_total - swap_free) // 2**20,
            "swap_percent": _pct(swap_total - swap_free, swap_total)}


def disk_state() -> list[dict]:
    disks, seen = [], set()
    for line in Path("/proc/mounts").read_text().splitlines():
        dev, mount, fstype = line.split()[:3]
        if not dev.startswith("/dev/") or "loop" in dev or "zram" in dev or dev in seen:
            continue
        seen.add(dev)
        mount = mount.replace("\\040", " ")
        try:
            u = shutil.disk_usage(mount)
        except OSError:
            continue
        label = {"/": "SD card (system)", "/boot/firmware": "SD card (boot)"}.get(mount, mount)
        disks.append({"label": label, "mount": mount, "total_gb": round(u.total / 1e9, 1),
                      "used_gb": round(u.used / 1e9, 1), "free_gb": round(u.free / 1e9, 1),
                      "percent": _pct(u.used, u.total)})
    return disks


def session_users() -> list[dict]:
    """Who is signed in: the TV desktop, SSH (PuTTY) windows, the keyboard console."""
    if not shutil.which("loginctl"):
        return []
    _, out = run(["loginctl", "list-sessions", "--no-legend"])
    ids = [line.split()[0] for line in out.splitlines() if line.split()]
    if not ids:
        return []
    props = ["Id", "Name", "Class", "Type", "Remote", "RemoteHost", "Service", "TTY", "Timestamp", "State"]
    _, out = run(["loginctl", "show-session", *ids, *[a for p in props for a in ("-p", p)]])
    users = []
    for block in out.strip().split("\n\n"):
        s = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if s.get("Class") != "user":
            continue
        service, tty = s.get("Service", ""), s.get("TTY", "")
        if s.get("Remote") == "yes" or service == "sshd":
            how = f"SSH from {s.get('RemoteHost') or 'unknown'}"
        elif s.get("Type") in ("wayland", "x11"):
            how = "TV desktop"
        elif tty:
            how = f"Keyboard console ({tty})"
        else:
            how = service or "Other"
        users.append({"user": s.get("Name", "?"), "how": how, "since": s.get("Timestamp", ""),
                      "state": s.get("State", "")})
    return users


def remote_devices() -> list[dict]:
    now = time.time()
    with _diag_lock:
        rows = [{"ip": ip, "device": v["device"], "seconds_ago": int(now - v["seen"])}
                for ip, v in _visitors.items() if now - v["seen"] < VISITOR_WINDOW]
    return sorted(rows, key=lambda r: r["seconds_ago"])


def diagnostics() -> dict:
    freq = {}
    try:
        cpu0 = Path("/sys/devices/system/cpu/cpu0/cpufreq")
        freq = {"mhz": int((cpu0 / "scaling_cur_freq").read_text()) // 1000,
                "max_mhz": int((cpu0 / "scaling_max_freq").read_text()) // 1000}
    except (OSError, ValueError):
        pass
    return {
        "cpu": {**cpu_state(), **freq, "load": [round(x, 2) for x in os.getloadavg()],
                "count": os.cpu_count()},
        "memory": memory_state(),
        "disks": disk_state(),
        "health": {**system_state(), "throttle": cached("throttle", 10, throttle_state)},
        "users": cached("users", 5, session_users),
        "devices": remote_devices(),
    }


def lan_ips() -> list[str]:
    """All of the Pi's IPv4 addresses on the home network (Wi-Fi and cable)."""
    ips = [local_ip()]
    code, out = run(["hostname", "-I"])
    if code == 0:
        ips += [ip for ip in out.split() if ":" not in ip and ip not in ips]
    return ips


def local_ip() -> str:
    """The Pi's address on the home network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def status(local: bool = False, show_pin: bool = False) -> dict:
    mains = browser_mains()
    open_browsers = {kind for _, kind, hub in mains if not hub}
    flatpaks = flatpaks_running()
    apps = []
    for app in APPS:
        running = (app["flatpak"] in flatpaks if app["kind"] == "flatpak"
                   else app["kind"] in open_browsers)
        apps.append({"id": app["id"], "name": app["name"], "blurb": app["blurb"],
                     "installed": is_installed(app), "running": running})
    return {
        "host": HOSTNAME,
        "remote_url": f"http://{local_ip()}:{PORT}/",
        "dry_run": DRY_RUN,
        "apps": apps,
        "home_screen": {"open": any(hub for _, _, hub in mains),
                        "available": bool(browser_path("chromium") or browser_path("brave"))},
        "volume": volume_state(),
        "input": input_state(),
        "assistant": assistant.state(),
        "https": _tls_ctx is not None,
        "system": system_state(),
        "pin_off_until": pin_off_until(),
        "claude_remote": cached("claude_remote", 10, claude_remote_state),
        "sofa": SOFA.state(gui_env()),
        # Today's PIN, for adding a new phone: shown on the TV's home screen and to phones that
        # really paired (not to anyone while the PIN is switched off).
        **({"pin": current_pin(), "pin_changes_at": f"{PIN_NEW_DAY_HOUR}:00"} if local or show_pin else {}),
    }


# ---------- actions ----------

def get_app(data: dict) -> dict:
    app = APPS_BY_ID.get(str(data.get("app", "")))
    if not app:
        raise HubError("Unknown app.")
    return app


def browser_argv(kind: str, url: str) -> list[str]:
    exe = browser_path(kind)
    if not exe:
        name = "Brave" if kind == "brave" else "Chromium"
        raise HubError(f"{name} isn't installed yet (phase 1 installs it).")
    return [exe, f"--app={url}", "--start-fullscreen"]


def action_launch(data: dict) -> str:
    app = get_app(data)
    if not is_installed(app):
        raise HubError(f"{app['name']} isn't installed yet (phase 1 installs it).")
    if app["kind"] == "flatpak":
        spawn(["flatpak", "run", app["flatpak"]])
    else:
        spawn(browser_argv(app["kind"], app["url"]))
    return f"Opening {app['name']} on the TV"


def close_kind(kind: str) -> int:
    pids = [pid for pid, k, hub in browser_mains() if k == kind and not hub]
    for pid in pids:
        stop_pid(pid)
    return len(pids)


def action_close(data: dict) -> str:
    if data.get("app") == "all":
        for app in APPS:
            if app["kind"] == "flatpak" and app["flatpak"] in flatpaks_running():
                log(f"stop: {app['flatpak']}" + (" (dry run)" if DRY_RUN else ""))
                if not DRY_RUN:
                    run(["flatpak", "kill", app["flatpak"]])
        close_kind("brave")
        close_kind("chromium")
        return "Closed everything"
    app = get_app(data)
    if app["kind"] == "flatpak":
        log(f"stop: {app['flatpak']}" + (" (dry run)" if DRY_RUN else ""))
        if not DRY_RUN:
            run(["flatpak", "kill", app["flatpak"]])
        return f"Closed {app['name']}"
    close_kind(app["kind"])
    if app["kind"] == "brave":
        return "Closed Brave (YouTube and YouTube Music)"
    return f"Closed {app['name']}"


def action_home_screen(data: dict) -> str:
    mains = browser_mains()
    if data.get("action") == "show":
        if any(hub for _, _, hub in mains):
            return "The home screen is already open"
        if not (browser_path("chromium") or browser_path("brave")):
            raise HubError("The home screen needs Chromium or Brave (phase 1 installs them).")
        spawn(["bash", str(KIOSK_SCRIPT)])
        return "Opening the home screen on the TV"
    if data.get("action") == "hide":
        for pid, _, hub in mains:
            if hub:
                stop_pid(pid)
        return "Home screen closed. The TV shows the desktop"
    raise HubError("Unknown home screen action.")


def action_volume(data: dict) -> str:
    if not shutil.which("wpctl"):
        raise HubError("Volume control isn't available on this Pi.")
    commands = {
        "up": ["wpctl", "set-volume", "-l", "1.0", SINK, "5%+"],
        "down": ["wpctl", "set-volume", SINK, "5%-"],
        "mute": ["wpctl", "set-mute", SINK, "toggle"],
    }
    argv = commands.get(str(data.get("action")))
    if not argv:
        raise HubError("Unknown volume action.")
    log("volume: " + " ".join(argv[1:]) + (" (dry run)" if DRY_RUN else ""))
    if not DRY_RUN and run(argv)[0] != 0:
        raise HubError("Couldn't change the volume.")
    return ""


def action_open_link(data: dict) -> str:
    url = str(data.get("url", "")).strip()
    if not url:
        raise HubError("Paste a link first.")
    if len(url) > 2000:
        raise HubError("That link is too long.")
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    host = (parts.hostname or "").lower()
    kind = LINK_HOSTS.get(host)
    if (parts.scheme not in ("http", "https") or not kind or parts.username
            or parts.password or port not in (None, 80, 443)):
        raise HubError("Only YouTube, YouTube Music and Spotify links can be sent to the TV.")
    if host == "m.youtube.com":
        host = "www.youtube.com"
    clean = parts._replace(scheme="https", netloc=host).geturl()
    spawn(browser_argv(kind, clean))
    return "Opening the link on the TV"


# ---------- remote control: keys, touchpad, typing (step 1.14) ----------
# Wayland (labwc, the default): vkbd.py (built-in virtual keyboard) and wlrctl (virtual pointer).
# X11 (only if switched for KDE Connect, step 1.12): xdotool.

KEYS = {  # button id -> key name (X keysym, "ctrl+"/"shift+"/"alt+" for shortcuts)
    "up": "Up", "down": "Down", "left": "Left", "right": "Right", "ok": "Return",
    "esc": "Escape", "back": "XF86Back",  # Alt+Left is taken by labwc (moves windows)
    "backspace": "BackSpace", "delete": "Delete", "space": "space",
    "tab": "Tab", "shift-tab": "shift+Tab", "fullscreen": "f", "home": "Home", "end": "End",
    "pageup": "Prior", "pagedown": "Next", "f1": "F1", "f5": "F5", "f11": "F11",
    "select-all": "ctrl+a", "copy": "ctrl+c", "paste": "ctrl+v", "cut": "ctrl+x", "undo": "ctrl+z",
    "find": "ctrl+f", "address": "ctrl+l", "switch-app": "alt+Tab",
}
BUTTONS = {"left": "1", "middle": "2", "right": "3"}
MEDIA = {"play-pause": ("play-pause", "XF86AudioPlay"), "next": ("next", "XF86AudioNext"),
         "previous": ("previous", "XF86AudioPrev")}
MAX_TEXT = 300
_input_lock = threading.Lock()


def input_backend() -> str | None:
    env = gui_env()
    if env.get("WAYLAND_DISPLAY"):
        return "wayland"
    if env.get("DISPLAY"):
        return "x11"
    return None


def input_tools(backend: str | None) -> list[str]:
    # Wayland keys and text go through vkbd.py (built in); wlrctl moves the mouse.
    return {"wayland": ["wlrctl"], "x11": ["xdotool"]}.get(backend or "", [])


def input_state() -> dict:
    backend = input_backend()
    missing = [t for t in input_tools(backend) if not shutil.which(t)]
    return {"available": bool(backend) and not missing, "backend": backend or "none",
            "missing": missing, "media": bool(shutil.which("playerctl"))}


def send_input(argv: list[str]) -> None:
    """Run one input program (wtype, wlrctl or xdotool) on the TV's desktop, in order."""
    if DRY_RUN:
        log("input: " + " ".join(argv) + " (dry run)")
        return
    env = gui_env()
    env.setdefault("LC_ALL", "C.UTF-8")  # wtype needs a UTF-8 locale for accents and emoji
    with _input_lock:
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=5, env=env)
        except (OSError, subprocess.TimeoutExpired) as err:
            log(f"input failed: {argv[0]}: {err}")
            raise HubError("The TV didn't respond. Is the Pi's desktop showing?")
    if r.returncode != 0:
        log(f"input failed: {' '.join(argv[:3])}: {r.stderr.strip()[:200]}")
        raise HubError("The TV didn't accept that. Is the Pi's desktop showing?")


def need_input() -> str:
    state = input_state()
    if state["backend"] == "none":
        raise HubError("The Pi's desktop isn't running, so there's nothing to control.")
    if state["missing"]:
        raise HubError("Remote control isn't installed yet (step 1.14 installs it).")
    return state["backend"]


def key_argv(backend: str, key: str) -> list[str]:
    if backend == "x11":
        return ["xdotool", "key", "--clearmodifiers", key]
    *mods, name = key.split("+")   # wtype: only a fallback, see vkbd.py
    argv = ["wtype"]
    for m in mods:
        argv += ["-M", m]
    argv += ["-k", name]
    for m in reversed(mods):
        argv += ["-m", m]
    return argv


_vkbd: vkbd.VirtualKeyboard | None = None


def keyboard() -> vkbd.VirtualKeyboard:
    global _vkbd
    env = gui_env()
    path = str(Path(env["XDG_RUNTIME_DIR"]) / env["WAYLAND_DISPLAY"])
    if _vkbd is None or _vkbd.path != path:
        _vkbd = vkbd.VirtualKeyboard(env["XDG_RUNTIME_DIR"], env["WAYLAND_DISPLAY"])
    return _vkbd


def press_key(backend: str, key: str, times: int = 1) -> None:
    """Press a key (or shortcut) on the TV. Wayland: vkbd (real key codes), wtype as fallback."""
    if DRY_RUN:
        log(f"input: key {key} x{times} (dry run)")
        return
    if backend == "x11":
        return send_input(["xdotool", "key", "--clearmodifiers", "--repeat", str(times), key])
    try:
        keyboard().press(key, times)
    except vkbd.WaylandError as err:
        log(f"input: virtual keyboard failed ({err}); trying wtype")
        if not shutil.which("wtype"):
            raise HubError("The TV didn't accept that. Is the Pi's desktop showing?")
        for _ in range(times):
            send_input(key_argv(backend, key))


def type_text(backend: str, text: str) -> str:
    if DRY_RUN:
        log(f"input: type {text!r} (dry run)")
        return text
    if backend == "x11":
        send_input(["xdotool", "type", "--clearmodifiers", "--delay", "12", "--", text])
        return text
    try:
        return keyboard().type(text)
    except vkbd.WaylandError as err:
        log(f"input: virtual keyboard failed ({err}); trying wtype")
        if not shutil.which("wtype"):
            raise HubError("The TV didn't accept that. Is the Pi's desktop showing?")
        send_input(["wtype", "-d", "8", "--", text])
        return text


def as_int(value, low: int, high: int) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        raise HubError("Bad number.")
    return max(low, min(high, number))


def action_key(data: dict) -> str:
    key = KEYS.get(str(data.get("key", "")))
    if not key:
        raise HubError("Unknown button.")
    times = as_int(data.get("times", 1), 1, 60)
    press_key(need_input(), key, times)
    return ""


def action_text(data: dict) -> str:
    """Type text. live=True is the Keyboard tab sending each letter as it's typed (spaces too)."""
    live = data.get("live") is True
    text = str(data.get("text", ""))
    text = "".join(ch for ch in text if ch == " " or ch.isprintable())  # no Enter, Tab, etc.
    if not text if live else not text.strip():
        raise HubError("Type something first.")
    if len(text) > MAX_TEXT:
        raise HubError(f"That's too long (up to {MAX_TEXT} letters at a time).")
    backend = need_input()
    typed = type_text(backend, text)
    if data.get("enter"):
        press_key(backend, "Return")
    if live:
        return ""
    if not typed.strip():
        raise HubError("The TV's keyboard can't type those characters.")
    return "Typed on the TV"


def action_pointer(data: dict) -> str:
    backend = need_input()
    kind = str(data.get("action", ""))
    if kind == "move":
        dx, dy = as_int(data.get("dx"), -800, 800), as_int(data.get("dy"), -800, 800)
        if dx or dy:
            send_input(["xdotool", "mousemove_relative", "--", str(dx), str(dy)] if backend == "x11"
                       else ["wlrctl", "pointer", "move", str(dx), str(dy)])
    elif kind == "click":
        button = str(data.get("button", "left"))
        if button not in BUTTONS:
            raise HubError("Unknown mouse button.")
        send_input(["xdotool", "click", BUTTONS[button]] if backend == "x11"
                   else ["wlrctl", "pointer", "click", button])
    elif kind == "scroll":
        steps = as_int(data.get("steps"), -10, 10)  # + is down, like a mouse wheel
        if steps:
            send_input(["xdotool", "click", "--repeat", str(abs(steps)), "5" if steps > 0 else "4"]
                       if backend == "x11" else ["wlrctl", "pointer", "scroll", str(steps * 15), "0"])
    else:
        raise HubError("Unknown touchpad action.")
    return ""


def action_media(data: dict) -> str:
    choice = MEDIA.get(str(data.get("action", "")))
    if not choice:
        raise HubError("Unknown media button.")
    command, fallback_key = choice
    # playerctl talks to whatever is playing (YouTube, YouTube Music and Spotify in the browser),
    # even when it isn't the window in front. If nothing answers, press the media key instead.
    if shutil.which("playerctl"):
        if DRY_RUN:
            log(f"media: playerctl {command} (dry run)")
            return ""
        code, _ = run(["playerctl", command], timeout=3)
        if code == 0:
            return ""
    if command == "play-pause":
        fallback_key = "space"  # Stremio and YouTube both pause with Space
    press_key(need_input(), fallback_key)
    return ""


def action_power(data: dict) -> str:
    kind = str(data.get("action", ""))
    if kind not in ("reboot", "poweroff") or data.get("confirm") is not True:
        raise HubError("Unknown power action.")
    log(f"power: {kind}" + (" (dry run)" if DRY_RUN else ""))
    if DRY_RUN:
        return "Test mode: the Pi would " + ("restart" if kind == "reboot" else "shut down")
    # The desktop user may restart without a password; if not, use cliff's sudo (no prompt).
    for argv in (["systemctl", "--no-ask-password", kind], ["sudo", "-n", "systemctl", kind]):
        if run(argv, timeout=10)[0] == 0:
            break
    else:
        raise HubError("The Pi said no. Restart it from the desktop menu instead.")
    if kind == "reboot":
        return "Restarting. The TV goes blank for about a minute"
    return "Shutting down. Wait for the green light to stop blinking before unplugging"


ACTIONS = {
    "/api/launch": action_launch,
    "/api/close": action_close,
    "/api/home-screen": action_home_screen,
    "/api/volume": action_volume,
    "/api/open-link": action_open_link,
    "/api/key": action_key,
    "/api/text": action_text,
    "/api/pointer": action_pointer,
    "/api/media": action_media,
    "/api/power": action_power,
}


# ---------- games (ROMs): list, upload, delete in ~/ROMs/<system> ----------
# Only these folders, only these file types. Files are stored, never run by the hub.

_ARCHIVES = (".zip", ".7z")
SYSTEMS = {  # folder -> (label, allowed file endings)
    "nes": ("NES", (".nes", ".fds", ".unf", ".unif") + _ARCHIVES),
    "snes": ("Super Nintendo", (".sfc", ".smc", ".fig", ".swc", ".bs") + _ARCHIVES),
    "n64": ("Nintendo 64", (".n64", ".z64", ".v64") + _ARCHIVES),
    "gb": ("Game Boy", (".gb",) + _ARCHIVES),
    "gbc": ("Game Boy Color", (".gbc", ".gb") + _ARCHIVES),
    "gba": ("Game Boy Advance", (".gba",) + _ARCHIVES),
    "megadrive": ("Sega Genesis", (".md", ".gen", ".smd", ".bin") + _ARCHIVES),
    "mastersystem": ("Sega Master System", (".sms",) + _ARCHIVES),
    "gamegear": ("Sega Game Gear", (".gg",) + _ARCHIVES),
    "psx": ("PlayStation", (".cue", ".bin", ".chd", ".pbp", ".m3u", ".iso", ".img")),
    "pcengine": ("PC Engine / TurboGrafx", (".pce", ".cue", ".bin", ".chd") + _ARCHIVES),
    "atari2600": ("Atari 2600", (".a26", ".bin") + _ARCHIVES),
    "arcade": ("Arcade", _ARCHIVES),
    "bios": ("BIOS files", (".bin", ".rom", ".zip")),
}
_rom_lock = threading.Lock()


def rom_target(system: str, name: str) -> Path:
    """The file's place in ~/ROMs/<system>, or HubError if the name or type isn't allowed."""
    if system not in SYSTEMS:
        raise HubError("Pick a game system first.")
    name = name.strip()
    bad = set('/\\:*?"<>|')
    if (not name or len(name) > 150 or name.startswith(".") or any(c in bad for c in name)
            or not name.isprintable()):
        raise HubError("That file name can't be used. Rename it on your phone or PC and try again.")
    if not name.lower().endswith(SYSTEMS[system][1]):
        kinds = ", ".join(SYSTEMS[system][1])
        raise HubError(f"{SYSTEMS[system][0]} games must be one of: {kinds}")
    return ROMS / system / name


def roms_state() -> dict:
    ROMS.mkdir(exist_ok=True)
    systems = []
    for key, (label, exts) in SYSTEMS.items():
        games = []
        folder = ROMS / key
        if folder.is_dir():
            for p in folder.iterdir():
                if p.name.startswith(".") or not p.is_file() or p.is_symlink():
                    continue
                st = p.stat()
                games.append({"name": p.name, "mb": round(st.st_size / 1048576, 1),
                              "added": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))})
        games.sort(key=lambda g: g["name"].lower())
        systems.append({"id": key, "label": label, "types": list(exts), "games": games})
    free = shutil.disk_usage(ROMS).free
    return {"ok": True, "systems": systems, "free_gb": round(free / 1024 ** 3, 1),
            "room_mb": max(0, (free - KEEP_FREE) // 1048576),
            "max_mb": MAX_UPLOAD // 1048576}


def save_rom(system: str, name: str, length: int, stream) -> str:
    """Copy an upload into place: into a hidden temp file first, then link it in, so a
    half-sent file never shows up and an existing game is never overwritten."""
    target = rom_target(system, name)
    if length <= 0:
        raise HubError("That file is empty.")
    if length > MAX_UPLOAD:
        raise HubError(f"That file is too big (the limit is {MAX_UPLOAD // 1048576} MB).")
    with _rom_lock:
        if shutil.disk_usage(ROMS).free - length < KEEP_FREE:
            raise HubError("Not enough room on the SD card: it needs 3 GB left free.")
        if target.exists():
            raise HubError(f"{target.name} is already there. Delete the old one first.")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".upload-{secrets.token_hex(6)}.part")
    left = length
    try:
        with open(tmp, "xb") as f:
            while left:
                chunk = stream.read(min(left, 1 << 20))
                if not chunk:
                    raise HubError("The upload stopped part way. Try again.")
                f.write(chunk)
                left -= len(chunk)
        with _rom_lock:
            try:
                os.link(tmp, target)   # fails if a file with this name appeared meanwhile
            except FileExistsError:
                raise HubError(f"{target.name} is already there. Delete the old one first.")
        if system == "bios":           # RetroArch looks for BIOS files in its own folder
            RA_SYSTEM.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(target, RA_SYSTEM / target.name)
    finally:
        tmp.unlink(missing_ok=True)
    log(f"games: added {system}/{target.name} ({length // 1048576} MB)")
    return f"Added {target.name}. In RetroArch: Import Content, Scan Directory, ROMs."


def action_rom_delete(data: dict) -> str:
    system, name = str(data.get("system", "")), str(data.get("name", ""))
    target = rom_target(system, name)
    if not target.is_file() or target.is_symlink():
        raise HubError("That game isn't there any more.")
    if DRY_RUN:
        log(f"games: would delete {system}/{name} (dry run)")
        return f"Test mode: {name} not deleted"
    target.unlink()
    if system == "bios":
        (RA_SYSTEM / target.name).unlink(missing_ok=True)
    log(f"games: deleted {system}/{name}")
    return f"Deleted {name}"


ACTIONS["/api/roms/delete"] = action_rom_delete


# ---------- pairing: each phone enters the PIN once ----------

_pair_lock = threading.Lock()
_pair_failures: list[float] = []


def write_private(path: Path, text: str) -> None:
    """Write a file only this user can read, replacing it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


PIN_NEW_DAY_HOUR = 4   # the PIN changes every day at 4 AM (Pi's local time)
PIN_DAILY = os.environ.get("TVHUB_PIN_DAILY", "1") != "0"
_pin_lock = threading.Lock()


def pin_day(t: float) -> str:
    """Which 'PIN day' a moment belongs to: days start at 4 AM, not midnight."""
    return time.strftime("%Y-%m-%d", time.localtime(t - PIN_NEW_DAY_HOUR * 3600))


def current_pin() -> str:
    """Today's pairing PIN. A new one is made every day; phones already paired stay paired."""
    with _pin_lock:
        try:
            pin = PIN_FILE.read_text().strip()
            made = PIN_FILE.stat().st_mtime
        except OSError:
            pin, made = "", 0.0
        fresh = not PIN_DAILY or pin_day(made) == pin_day(time.time())
        if pin.isdigit() and 4 <= len(pin) <= 10 and fresh:
            return pin
        new = f"{secrets.randbelow(10**6):06d}"
        while new == pin:
            new = f"{secrets.randbelow(10**6):06d}"
        write_private(PIN_FILE, new + "\n")
        log("pairing: made today's new PIN" if pin else f"made a new pairing PIN in {PIN_FILE}")
        return new


def keep_pin_current() -> None:
    """Change the PIN soon after 4 AM even if nobody asks for it (so --pin shows the right one)."""
    while True:
        time.sleep(300)
        try:
            current_pin()
        except OSError as err:
            log(f"pairing: couldn't renew the PIN: {err}")


def load_devices() -> dict:
    try:
        data = json.loads(DEVICES_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def pin_off_until() -> int:
    """0 when the PIN is needed (normal). While it's switched off: when it comes back on."""
    try:
        until = int(PIN_OFF_FILE.read_text().strip())
    except (OSError, ValueError):
        return 0
    if until > time.time():
        return until
    PIN_OFF_FILE.unlink(missing_ok=True)
    log("pairing: PIN is needed again (the 24-hour switch-off ended)")
    return 0


def action_pin_mode(data: dict) -> str:
    if data.get("off"):
        until = int(time.time()) + PIN_OFF_HOURS * 3600
        write_private(PIN_OFF_FILE, f"{until}\n")
        log(f"pairing: PIN switched OFF for {PIN_OFF_HOURS} h")
        return f"PIN off: any device on the home network can use the remote for {PIN_OFF_HOURS} hours"
    PIN_OFF_FILE.unlink(missing_ok=True)
    log("pairing: PIN switched back ON")
    return "PIN on: only paired phones can use the remote"


ACTIONS["/api/pin-mode"] = action_pin_mode


# ---------- Claude Remote Control service (step 1.16) ----------
CLAUDE_REMOTE_STATUS = HERE.parent / "scripts" / "claude-remote" / "status.sh"
CLAUDE_REMOTE_WORDS = {
    "running": "On: open the Claude app > Code on your phone",
    "waiting-network": "Waiting for the internet",
    "retrying": "Stopped for a moment, starting again by itself",
    "needs-answer": "Waiting for a one-time answer on the Pi (ask Claude in PuTTY)",
    "signed-out": "Claude on the Pi needs signing in again (run claude, then /login, in PuTTY)",
    "stopped": "Off",
    "not-installed": "Not set up yet (step 1.16)",
}


def claude_remote_state() -> dict:
    code, out = run(["bash", str(CLAUDE_REMOTE_STATUS)], timeout=5)
    word, _, detail = out.strip().partition(" ")
    if code != 0 or word not in CLAUDE_REMOTE_WORDS:
        return {"state": "unknown", "text": "Can't tell right now", "ok": False}
    text = CLAUDE_REMOTE_WORDS[word]
    if word == "running" and detail.startswith("since "):
        text += f" (since {detail[6:]})"
    return {"state": word, "text": text, "ok": word == "running",
            "can_restart": word not in ("not-installed",)}


def action_claude_remote(data: dict) -> str:
    if data.get("confirm") is not True:
        raise HubError("Restart not confirmed.")
    if claude_remote_state().get("state") == "not-installed":
        raise HubError("Claude remote isn't set up yet (step 1.16).")
    log("claude-remote: restart" + (" (dry run)" if DRY_RUN else ""))
    if DRY_RUN:
        return "Test mode: Claude remote would restart"
    run(["systemctl", "--user", "reset-failed", "claude-remote.service"], timeout=10)
    if run(["systemctl", "--user", "enable", "--now", "claude-remote-check.timer"], timeout=10)[0] != 0 \
            or run(["systemctl", "--user", "enable", "claude-remote.service"], timeout=10)[0] != 0 \
            or run(["systemctl", "--user", "restart", "claude-remote.service"], timeout=30)[0] != 0:
        raise HubError("Couldn't restart it. In PuTTY: bash ~/RasPi/scripts/phase1/90-claude-remote.sh --restart")
    _cache.pop("claude_remote", None)
    return "Claude remote restarting. In the Claude app it shows up again in about 30 seconds"


ACTIONS["/api/claude-remote"] = action_claude_remote


# ---------- sofa mode: everything on the TV bigger (display.py) ----------

SOFA = display.Sofa(CONFIG / "sofa.json", log=log, dry_run=DRY_RUN)


def action_sofa(data: dict) -> str:
    level = str(data.get("level", "")).lower()
    level = {"on": "big", "true": "big", "false": "off", "normal": "off"}.get(level, level)
    try:
        return SOFA.set(gui_env(), level)
    except display.DisplayError as err:
        raise HubError(str(err))


ACTIONS["/api/sofa"] = action_sofa


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_loopback(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def pair(data: dict, client: str) -> str:
    """Check the PIN and return a new device token, or raise HubError."""
    with _pair_lock:
        now = time.monotonic()
        _pair_failures[:] = [t for t in _pair_failures if now - t < PIN_LOCK_S]
        if len(_pair_failures) >= PIN_TRIES:
            raise HubError("Too many wrong PINs. Wait 10 minutes and try again.")
        pin = str(data.get("pin", "")).strip()
        if not hmac.compare_digest(pin.encode(), current_pin().encode()):
            _pair_failures.append(now)
            log(f"pairing: wrong PIN from {client}")
            raise HubError("That PIN isn't right. Today's PIN is on the TV's home screen, "
                           "or on a phone that's already set up (Apps tab, Phone PIN).")
        name = "".join(ch for ch in str(data.get("name", "")) if ch.isprintable())[:40] or "Phone"
        token = secrets.token_urlsafe(32)
        devices = load_devices()
        devices[token_hash(token)] = {"name": name, "added": time.strftime("%Y-%m-%d"), "ip": client}
        if len(devices) > MAX_DEVICES:  # forget the oldest
            for key in list(devices)[: len(devices) - MAX_DEVICES]:
                del devices[key]
        write_private(DEVICES_FILE, json.dumps(devices, indent=1))
        log(f"pairing: paired '{name}' from {client}")
        return token


# ---------- web server ----------

def client_allowed(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in TAILSCALE)


def host_allowed(header: str) -> bool:
    if header.startswith("["):  # [IPv6]:port
        host = header[1:].split("]", 1)[0]
    else:
        host = header.rsplit(":", 1)[0] if header.count(":") == 1 else header
    host = host.lower().rstrip(".")
    if host in ALLOWED_HOSTS:
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                "frame-ancestors 'none'"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "TVHub/1"
    sys_version = ""
    protocol_version = "HTTP/1.1"  # keep the connection open: snappier touchpad

    def log_message(self, fmt, *args):
        # Skip the frequent, boring ones (keeps the SD card's log small).
        if not any(p in self.path for p in ("/api/status", "/api/diagnostics", "/api/pointer", "/api/key")):
            log(f"{self.client_address[0]} {fmt % args}")

    def send_body(self, code: int, ctype: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data: dict, code: int = 200) -> None:
        self.send_body(code, "application/json", json.dumps(data).encode())

    def guard(self) -> bool:
        if not client_allowed(self.client_address[0]):
            self.send_json({"ok": False, "error": "Only devices on the home network can use this."}, 403)
            return False
        if not host_allowed(self.headers.get("Host", "")):
            self.send_json({"ok": False, "error": "Unknown host name."}, 403)
            return False
        return True

    def paired(self) -> bool:
        """The TV itself, or a phone that entered the PIN once (it keeps a cookie)."""
        if is_loopback(self.client_address[0]) or pin_off_until():
            return True
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return False
        morsel = jar.get(COOKIE)
        return bool(morsel and morsel.value) and token_hash(morsel.value) in load_devices()

    def has_device_cookie(self) -> bool:
        """A phone that entered the PIN (ignores the PIN-off switch)."""
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return False
        return bool(morsel and morsel.value) and token_hash(morsel.value) in load_devices()

    def need_pairing(self) -> None:
        self.send_json({"ok": False, "pair": True, "host": HOSTNAME,
                        "error": "Enter the PIN to use this phone as a remote."}, 401)

    def do_GET(self):
        if not self.guard():
            return
        path = urlsplit(self.path).path
        if path == "/api/status":
            if not self.paired():
                return self.need_pairing()
            note_visitor(self.client_address[0], self.headers.get("User-Agent", ""))
            local = is_loopback(self.client_address[0])
            return self.send_json(status(local=local, show_pin=local or self.has_device_cookie()))
        if path == "/api/diagnostics":
            if not self.paired():
                return self.need_pairing()
            return self.send_json(diagnostics())
        if path == "/api/roms":
            if not self.paired():
                return self.need_pairing()
            return self.send_json(roms_state())
        if path == "/tv-remote-ca.crt":
            der = tlsutil.ca_der(CONFIG)
            if not der:
                return self.send_json({"ok": False, "error": "https isn't set up on the Pi yet."}, 404)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-x509-ca-cert")
            self.send_header("Content-Disposition", f'attachment; filename="{HOSTNAME}-tv-remote.crt"')
            self.send_header("Content-Length", str(len(der)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(der)
            return
        page = PAGES.get(path)
        if not page:
            return self.send_json({"ok": False, "error": "Not found."}, 404)
        self.send_body(200, page[1], (STATIC / page[0]).read_bytes())

    def read_json(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if not 0 <= length <= MAX_BODY:
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def do_POST(self):
        self.close_connection = True  # until the body has been read
        if not self.guard():
            return
        if self.headers.get("X-TV-Hub") != "1":
            return self.send_json({"ok": False, "error": "Missing X-TV-Hub header."}, 403)
        url = urlsplit(self.path)
        path = url.path
        if path == "/api/roms/upload":
            return self.upload_rom(url.query)
        if path == "/api/assistant":
            return self.ask_assistant()
        action = ACTIONS.get(path)
        if not action and path != "/api/pair":
            return self.send_json({"ok": False, "error": "Not found."}, 404)
        data = self.read_json()
        if data is None:
            return self.send_json({"ok": False, "error": "Bad request."}, 400)
        self.close_connection = False
        if path == "/api/pair":
            try:
                token = pair(data, self.client_address[0])
            except HubError as err:
                return self.send_json({"ok": False, "error": str(err)}, 403)
            body = json.dumps({"ok": True, "message": "Paired. This phone is now a remote"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie", f"{COOKIE}={token}; Max-Age={COOKIE_AGE}; Path=/; "
                                           "HttpOnly; SameSite=Strict")
            for key, value in SECURITY_HEADERS.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
            return
        if not self.paired():
            return self.need_pairing()
        try:
            self.send_json({"ok": True, "message": action(data)})
        except HubError as err:
            self.send_json({"ok": False, "error": str(err)}, 400)

    def device_key(self) -> str:
        """Which phone this is, for keeping its own conversation with Claude."""
        try:
            morsel = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            morsel = None
        return token_hash(morsel.value)[:16] if morsel and morsel.value else self.client_address[0]

    def ask_assistant(self) -> None:
        if not self.paired():
            return self.need_pairing()
        data = self.read_json()
        if data is None:
            return self.send_json({"ok": False, "error": "Bad request."}, 400)
        self.close_connection = False
        try:
            answer = assistant.ask(self.device_key(), data.get("text", ""), HOSTNAME,
                                   CONFIG / "assistant", new_chat=data.get("new") is True,
                                   dry_run=DRY_RUN, log=log)
        except assistant.AssistantError as err:
            return self.send_json({"ok": False, "error": str(err)}, 400)
        self.send_json({"ok": True, **answer})

    def upload_rom(self, query: str) -> None:
        """The file is the raw request body; the system and file name are in the URL.
        Everything is checked before any of the body is read."""
        if not self.paired():
            return self.need_pairing()
        q = parse_qs(query)
        system = (q.get("system") or [""])[0]
        name = (q.get("name") or [""])[0]
        try:
            length = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            length = -1
        if length < 0:
            return self.send_json({"ok": False, "error": "Bad request."}, 400)
        if DRY_RUN:
            return self.send_json({"ok": False, "error": "Test mode: uploads are off."}, 400)
        self.connection.settimeout(120)  # give up on a phone that went away mid-upload
        try:
            message = save_rom(system, name, length, self.rfile)
        except HubError as err:
            return self.send_json({"ok": False, "error": str(err)}, 400)
        except OSError as err:
            log(f"games: upload failed: {err}")
            return self.send_json({"ok": False, "error": "The upload failed. Try again."}, 500)
        finally:
            self.connection.settimeout(None)
        self.close_connection = False
        self.send_json({"ok": True, "message": message})


class HubServer(ThreadingHTTPServer):
    """http and https on the same port: a TLS hello starts with byte 0x16, plain HTTP never does.
    One port means no new firewall rule. The TV (localhost) keeps using plain http."""
    daemon_threads = True

    def finish_request(self, request, client_address):
        ctx = _tls_ctx
        wrapped = None
        if ctx is not None:
            try:
                request.settimeout(15)
                first = request.recv(1, socket.MSG_PEEK)
                if first == b"\x16":
                    request = wrapped = ctx.wrap_socket(request, server_side=True)
                request.settimeout(300)   # long enough for a Claude answer
            except (OSError, ssl.SSLError) as err:
                # Usually a phone that doesn't trust the certificate yet: it hangs up. Log others.
                if "CERTIFICATE_UNKNOWN" not in str(err) and "EOF" not in str(err):
                    log(f"https: handshake with {client_address[0]} failed: {err}")
                return
        try:
            self.RequestHandlerClass(request, client_address, self)
        finally:
            if wrapped is not None:
                try:
                    wrapped.close()
                except OSError:
                    pass


def keep_certificate_current() -> None:
    """If the Pi's address changes (new router, DHCP), make a certificate for the new one."""
    while True:
        time.sleep(600)
        try:
            if _tls_ctx is not None and tlsutil.ensure_leaf(CONFIG / "tls", HOSTNAME, lan_ips()):
                _tls_ctx.load_cert_chain(CONFIG / "tls" / "server.crt", CONFIG / "tls" / "server.key")
                log("https: new address, new certificate loaded")
        except (OSError, RuntimeError, ssl.SSLError, subprocess.TimeoutExpired) as err:
            log(f"https: couldn't renew the certificate: {err}")


def main() -> None:
    global _tls_ctx
    current_pin()  # make one on first start
    threading.Thread(target=SOFA.keep_applied, args=(gui_env, threading.Event()), daemon=True).start()
    threading.Thread(target=keep_pin_current, daemon=True).start()
    if os.environ.get("TVHUB_HTTPS", "1") != "0":
        _tls_ctx = tlsutil.make_context(CONFIG, HOSTNAME, lan_ips(), log)
        if _tls_ctx is not None:
            threading.Thread(target=keep_certificate_current, daemon=True).start()
    server = HubServer((BIND, PORT), Handler)
    log(f"TV Hub: remote http://{local_ip()}:{PORT}/  TV screen http://localhost:{PORT}/tv"
        + (f"  app (https): https://{local_ip()}:{PORT}/" if _tls_ctx else "  (https off)")
        + ("  [DRY RUN: actions are only logged]" if DRY_RUN else ""))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
