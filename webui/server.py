#!/usr/bin/env python3
"""TV Hub for redcell03: a home screen for the TV and a remote for phones and PCs.

  http://<pi>:8080/     the remote (phone or PC)
  http://<pi>:8080/tv   the home screen shown full screen on the TV
  The remote also has a read-only "Pi health" section (CPU, memory, disk, who is signed in).

Runs as a systemd user service (installed by scripts/phase1/60-tv-hub.sh) and uses
only the Python standard library. It can only start and stop the fixed list of apps
below, change the volume, and open YouTube or Spotify links. It never runs a command
sent by a browser.

Safety:
  - Answers only devices on the home network, the Pi itself, or Tailscale (100.64.0.0/10).
  - Answers only to the Pi's own names or an IP address (blocks DNS-rebinding tricks).
  - Every action needs the X-TV-Hub header, which other websites can't send (blocks
    a web page on your phone quietly pressing buttons here).

Settings (environment): TVHUB_PORT (8080), TVHUB_BIND (0.0.0.0),
TVHUB_HOSTS (extra host names, comma-separated), TVHUB_DRYRUN=1 (log actions, change nothing).
"""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
PORT = int(os.environ.get("TVHUB_PORT", "8080"))
BIND = os.environ.get("TVHUB_BIND", "0.0.0.0")
DRY_RUN = os.environ.get("TVHUB_DRYRUN") == "1"
HUB_PROFILE = Path.home() / ".config" / "tv-hub" / "browser"
KIOSK_SCRIPT = HERE / "tv-kiosk.sh"
MAX_BODY = 4096
SINK = "@DEFAULT_AUDIO_SINK@"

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
}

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
    if not env.get("WAYLAND_DISPLAY") and Path(runtime, "wayland-0").exists():
        env["WAYLAND_DISPLAY"] = "wayland-0"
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
        kind = BROWSER_EXES.get(os.path.basename(args[0].decode(errors="replace")))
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


def local_ip() -> str:
    """The Pi's address on the home network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def status() -> dict:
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
        "system": system_state(),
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


ACTIONS = {
    "/api/launch": action_launch,
    "/api/close": action_close,
    "/api/home-screen": action_home_screen,
    "/api/volume": action_volume,
    "/api/open-link": action_open_link,
}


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

    def log_message(self, fmt, *args):
        if "/api/status" not in self.path and "/api/diagnostics" not in self.path:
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

    def do_GET(self):
        if not self.guard():
            return
        path = urlsplit(self.path).path
        if path == "/api/status":
            note_visitor(self.client_address[0], self.headers.get("User-Agent", ""))
            return self.send_json(status())
        if path == "/api/diagnostics":
            return self.send_json(diagnostics())
        page = PAGES.get(path)
        if not page:
            return self.send_json({"ok": False, "error": "Not found."}, 404)
        self.send_body(200, page[1], (STATIC / page[0]).read_bytes())

    def do_POST(self):
        if not self.guard():
            return
        if self.headers.get("X-TV-Hub") != "1":
            return self.send_json({"ok": False, "error": "Missing X-TV-Hub header."}, 403)
        action = ACTIONS.get(urlsplit(self.path).path)
        if not action:
            return self.send_json({"ok": False, "error": "Not found."}, 404)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self.send_json({"ok": False, "error": "Bad request."}, 400)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self.send_json({"ok": False, "error": "Bad request."}, 400)
        try:
            self.send_json({"ok": True, "message": action(data)})
        except HubError as err:
            self.send_json({"ok": False, "error": str(err)}, 400)


def main() -> None:
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    server.daemon_threads = True
    log(f"TV Hub: remote http://{local_ip()}:{PORT}/  TV screen http://localhost:{PORT}/tv"
        + ("  [DRY RUN: actions are only logged]" if DRY_RUN else ""))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
