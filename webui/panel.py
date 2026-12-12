#!/usr/bin/env python3
"""TV control panel: a small "Menu" tab that floats over every app on the TV (Stremio, YouTube,
games, the desktop) and drops down into a big control panel when clicked.

  - Tucked away: a small, see-through "☰ Menu" tab with the time. Click it to open the panel.
  - Movable: drag the tab, or the "Move" handle on the open panel, anywhere on the screen.
    The spot is remembered (~/.config/tv-hub/panel.json).
  - The panel shows what's playing, which apps are open, volume, Wi-Fi, the Pi's temperature,
    and has big buttons for play/pause, volume, back, full screen, switching and closing apps,
    the TV home screen and sofa mode (Normal / Big / Bigger).
  - It folds itself away after 30 seconds without use, or with "Hide".
  - Sofa mode: the panel sits on the desktop's screen, so it grows with sofa mode by itself;
    it also shrinks its own writing if it wouldn't fit on the screen.
  - `pkill -USR1 -f webui/panel.py` opens or closes it (for a keyboard shortcut, if wanted).

It is a GTK window on the desktop's top layer (gtk-layer-shell on labwc), so it stays above
full-screen video, and it never takes the keyboard: keys from the buttons and the phone remote
still go to the app underneath. Every button calls the TV Hub on localhost (the same fixed
actions as the phone remote), so the panel can't do anything the hub can't.

Installed and started by scripts/phase1/95-tv-panel.sh (step 1.17), as the user service
tv-panel. Test without the hub: TVHUB_PORT=<port of a test hub>.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell
except (ValueError, ImportError):
    GtkLayerShell = None
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

PORT = os.environ.get("TVHUB_PORT", "8080")
BASE = f"http://127.0.0.1:{PORT}"
CONFIG = Path(os.environ.get("TVHUB_CONFIG") or Path.home() / ".config" / "tv-hub")
STATE_FILE = CONFIG / "panel.json"
HIDE_AFTER_S = 30          # fold away after this long without use
REFRESH_S = 2              # how often the open panel updates its information
BASE_PX = 24               # writing size on a 1080p TV at normal size (sofa mode grows it)
DRAG_PX = 8                # moving the mouse less than this is a click, not a drag

APPS = [("stremio", "Stremio"), ("youtube", "YouTube"), ("ytmusic", "YT Music"),
        ("spotify", "Spotify"), ("retroarch", "Games")]
PLAYERS = {"brave": "Brave", "chromium": "Chromium", "stremio": "Stremio", "retroarch": "RetroArch"}

CSS = """
window.tvpanel, window.tvpanel decoration {{ background: transparent; box-shadow: none; }}
.tvpanel * {{ font-family: "Noto Sans", "DejaVu Sans", sans-serif; font-size: {base}px; color: #f3f5f9; }}
.pill {{ background: rgba(16, 20, 28, 0.62); border-radius: 999px; padding: {pad_s}px {pad_l}px;
        border: 2px solid rgba(255,255,255,0.18); }}
.pill:hover, .pill.hot {{ background: rgba(28, 34, 46, 0.96); border-color: #6ea8ff; }}
.pill label {{ font-weight: 600; }}
.card {{ background: rgba(14, 17, 24, 0.96); border-radius: {radius}px; padding: {pad_l}px;
        border: 2px solid rgba(255,255,255,0.14); }}
.grip {{ background: #262c38; border-radius: {radius_s}px; padding: {pad_s}px {pad_l}px; }}
.grip:hover {{ background: #33405a; }}
.clock {{ font-size: {clock}px; font-weight: 300; }}
.muted {{ color: #a9b2c3; }}
.now {{ font-size: {big}px; font-weight: 700; }}
.section {{ color: #a9b2c3; font-size: {small}px; font-weight: 700; margin-top: {pad_s}px; }}
.tvpanel button {{ background: #232936; border-radius: {radius_s}px; padding: {pad_s}px {pad_m}px;
        border: 2px solid transparent; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none;
        background-image: none; min-height: 0; }}
.tvpanel button:hover {{ background: #2f3a52; border-color: #6ea8ff; }}
.tvpanel button:active {{ background: #4a5f8a; }}
.tvpanel button.on {{ background: #2d6cdf; }}
.tvpanel button.open {{ border-color: #3ddc84; }}
.tvpanel button.danger {{ background: #4a2329; }}
.tvpanel button.danger:hover {{ background: #6a2c35; border-color: #ff6b6b; }}
.toast {{ color: #ffd479; font-weight: 600; }}
"""


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


# ---------- talking to the TV Hub and the system (run in a worker thread) ----------

def hub(path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json", "X-TV-Hub": "1"})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return json.load(res)
    except urllib.error.HTTPError as err:
        try:
            return json.load(err)
        except ValueError:
            return {"ok": False, "error": f"HTTP {err.code}"}
    except (OSError, ValueError) as err:
        return {"ok": False, "error": f"The TV Hub isn't answering ({err})"}


def run(argv: list[str], timeout: float = 3) -> str:
    if not shutil.which(argv[0]):
        return ""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def now_playing() -> dict | None:
    """What's playing, from any app that tells the desktop (YouTube, YouTube Music, Spotify)."""
    out = run(["playerctl", "-a", "metadata", "--format",
               "{{status}}\t{{playerName}}\t{{artist}}\t{{title}}"])
    best = None
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 4 or not parts[3].strip():
            continue
        item = {"status": parts[0], "player": parts[1], "artist": parts[2].strip(), "title": parts[3].strip()}
        if item["status"] == "Playing":
            return item
        best = best or item
    return best


def split_nmcli(line: str) -> list[str]:
    """nmcli -t separates fields with ':' and writes a ':' inside a value as '\\:'."""
    fields, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur, esc = cur + ch, False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append(cur)
            cur = ""
        else:
            cur += ch
    return fields + [cur]


def network() -> str:
    out = run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "device", "wifi", "list", "--rescan", "no"])
    for line in out.splitlines():
        f = split_nmcli(line)
        if len(f) >= 3 and f[0] == "yes":
            return f"Wi-Fi {f[1] or '(hidden)'} · signal {f[2]}%"
    devs = run(["nmcli", "-t", "-f", "TYPE,STATE", "device"])
    if any(split_nmcli(l)[:2] == ["ethernet", "connected"] for l in devs.splitlines()):
        return "Network cable"
    if devs:
        return "No network!"
    return ""


def gather() -> dict:
    return {"status": hub("/api/status"), "playing": now_playing(), "network": network()}


# ---------- the panel ----------

class Panel:
    def __init__(self) -> None:
        self.expanded = False
        self.pos = self.load_pos()
        self.last_use = time.monotonic()
        self.drag = None          # {"x", "y", "moved", "busy"} while the mouse button is down
        self.status: dict = {}
        self.base = BASE_PX
        self.busy = False
        self.toast_id = 0

        self.win = Gtk.Window(title="TV control panel")
        self.win.get_style_context().add_class("tvpanel")
        self.win.set_decorated(False)
        self.win.set_resizable(False)
        self.win.set_accept_focus(False)
        visual = self.win.get_screen().get_rgba_visual()
        if visual:
            self.win.set_visual(visual)
        self.win.set_app_paintable(True)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.set_css(self.base)
        if GtkLayerShell and GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(self.win)
            GtkLayerShell.set_namespace(self.win, "tv-panel")
            GtkLayerShell.set_layer(self.win, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.TOP, True)
            GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.LEFT, True)
            GtkLayerShell.set_exclusive_zone(self.win, -1)   # measure from the screen's corner
            if hasattr(GtkLayerShell, "set_keyboard_mode"):
                GtkLayerShell.set_keyboard_mode(self.win, GtkLayerShell.KeyboardMode.NONE)
            else:
                GtkLayerShell.set_keyboard_interactivity(self.win, False)
            self.layer = True
        else:
            log("gtk-layer-shell isn't available: the panel can't float above other apps")
            self.layer = False
            self.win.set_keep_above(True)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.set_homogeneous(False)
        self.stack.set_hhomogeneous(False)
        self.stack.set_vhomogeneous(False)
        self.stack.add_named(self.build_pill(), "pill")
        self.stack.add_named(self.build_card(), "card")
        self.win.add(self.stack)
        self.win.connect("destroy", lambda *_: Gtk.main_quit())
        self.win.connect("motion-notify-event", self.on_any_motion)
        self.win.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
        self.tick()
        self.win.show_all()
        self.show_pill()
        GLib.timeout_add_seconds(1, self.tick)
        GLib.timeout_add_seconds(REFRESH_S, self.refresh)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self.on_signal)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: Gtk.main_quit() or False)
        log(f"TV panel ready (layer shell: {'yes' if self.layer else 'no'}, hub {BASE})")

    # ---- looks ----
    def set_css(self, base: int) -> None:
        b = base
        self.css.load_from_data(CSS.format(
            base=b, small=round(b * 0.8), big=round(b * 1.15), clock=round(b * 1.6),
            pad_s=round(b * 0.3), pad_m=round(b * 0.6), pad_l=round(b * 0.75),
            radius=round(b * 0.9), radius_s=round(b * 0.5)).encode())

    def screen_size(self) -> tuple[int, int]:
        display = Gdk.Display.get_default()
        mon = None
        if self.win.get_window() is not None:
            mon = display.get_monitor_at_window(self.win.get_window())
        mon = mon or display.get_monitor(0)
        geo = mon.get_geometry() if mon else None
        return (geo.width, geo.height) if geo else (1920, 1080)

    def fit(self) -> None:
        """Shrink the writing until the open panel fits on the screen (sofa mode, small TVs)."""
        sw, sh = self.screen_size()
        base = BASE_PX
        for _ in range(12):
            self.set_css(base)
            w, h = self.card.get_preferred_size()[1].width, self.card.get_preferred_size()[1].height
            if (w <= sw * 0.96 and h <= sh * 0.94) or base <= 11:
                break
            base = max(11, int(base * 0.9))
        self.base = base

    # ---- building ----
    def button(self, text: str, cb, *args, css: str = "") -> Gtk.Button:
        b = Gtk.Button(label=text)
        b.set_can_focus(False)
        if css:
            b.get_style_context().add_class(css)
        b.connect("clicked", lambda *_: (self.used(), cb(*args)))
        return b

    def row(self, *buttons) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_homogeneous(True)
        for b in buttons:
            box.pack_start(b, True, True, 0)
        return box

    def label(self, text: str = "", css: str = "", wrap: bool = False) -> Gtk.Label:
        lab = Gtk.Label(label=text, xalign=0)
        if css:
            for c in css.split():
                lab.get_style_context().add_class(c)
        if wrap:
            lab.set_line_wrap(True)
            lab.set_max_width_chars(42)
            lab.set_lines(2)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
        return lab

    def draggable(self, child: Gtk.Widget, on_click) -> Gtk.EventBox:
        box = Gtk.EventBox()
        box.add(child)
        box.set_above_child(True)
        box.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                       | Gdk.EventMask.POINTER_MOTION_MASK)
        box.connect("button-press-event", self.on_press)
        box.connect("motion-notify-event", self.on_motion)
        box.connect("button-release-event", lambda w, e: self.on_release(e, on_click))
        return box

    def build_pill(self) -> Gtk.Widget:
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        inner.get_style_context().add_class("pill")
        self.pill_label = self.label("☰  Menu")
        self.pill_clock = self.label("", "muted")
        inner.pack_start(self.pill_label, False, False, 0)
        inner.pack_start(self.pill_clock, False, False, 0)
        self.pill_box = inner
        box = self.draggable(inner, self.show_card)
        box.connect("enter-notify-event", lambda *_: inner.get_style_context().add_class("hot"))
        box.connect("leave-notify-event", lambda *_: inner.get_style_context().remove_class("hot"))
        return box

    def build_card(self) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("card")
        self.card = card

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        grip_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        grip_inner.get_style_context().add_class("grip")
        grip_inner.pack_start(self.label("✥  Move"), False, False, 0)
        top.pack_start(self.draggable(grip_inner, None), False, False, 0)
        self.clock = self.label("", "clock")
        self.date = self.label("", "muted")
        clockbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        clockbox.pack_start(self.clock, False, False, 0)
        clockbox.pack_start(self.date, False, False, 0)
        top.pack_start(clockbox, True, True, 0)
        top.pack_end(self.button("Hide  ▲", self.show_pill), False, False, 0)
        card.pack_start(top, False, False, 0)

        self.now = self.label("Nothing playing", "now", wrap=True)
        self.now_sub = self.label("", "muted", wrap=True)
        self.info = self.label("", "muted", wrap=True)
        self.info2 = self.label("", "muted", wrap=True)
        for w in (self.now, self.now_sub, self.info, self.info2):
            card.pack_start(w, False, False, 0)
        self.toast = self.label("", "toast")
        self.toast.set_no_show_all(True)
        card.pack_start(self.toast, False, False, 0)

        card.pack_start(self.label("PLAYING", "section"), False, False, 0)
        card.pack_start(self.row(
            self.button("◀◀ Rewind", self.key, "left"),
            self.button("▶ ❚❚ Play / Pause", self.media, "play-pause"),
            self.button("Forward ▶▶", self.key, "right"),
            self.button("⏮ Previous", self.media, "previous"),
            self.button("Next ⏭", self.media, "next"),
        ), False, False, 0)
        self.mute_btn = self.button("Mute", self.volume, "mute")
        card.pack_start(self.row(
            self.button("Volume −", self.volume, "down"),
            self.button("Volume +", self.volume, "up"),
            self.mute_btn,
        ), False, False, 0)

        card.pack_start(self.label("SCREEN", "section"), False, False, 0)
        card.pack_start(self.row(
            self.button("← Back", self.key, "back"),
            self.button("Esc", self.key, "esc"),
            self.button("Full screen", self.key, "f11"),
            self.button("Switch app", self.key, "switch-app"),
            self.button("⌂ TV Home", self.action, "/api/home-screen", {"action": "show"}, "Opening the home screen"),
        ), False, False, 0)

        card.pack_start(self.label("OPEN AN APP  (green = already open)", "section"), False, False, 0)
        self.app_btns = {}
        for app_id, name in APPS:
            self.app_btns[app_id] = self.button(name, self.action, "/api/launch", {"app": app_id}, f"Opening {name}")
        card.pack_start(self.row(*self.app_btns.values()), False, False, 0)

        card.pack_start(self.label("CLOSE", "section"), False, False, 0)
        self.close_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.close_row.set_homogeneous(True)
        card.pack_start(self.close_row, False, False, 0)
        self.close_ids: list[str] = []
        self.fill_close_row([])

        card.pack_start(self.label("WRITING SIZE (SOFA MODE)", "section"), False, False, 0)
        self.sofa_btns = {
            "off": self.button("Normal", self.sofa, "off"),
            "big": self.button("Big", self.sofa, "big"),
            "bigger": self.button("Bigger", self.sofa, "bigger"),
        }
        card.pack_start(self.row(*self.sofa_btns.values()), False, False, 0)
        return card

    def fill_close_row(self, running: list[str]) -> None:
        if running == self.close_ids and self.close_row.get_children():
            return
        self.close_ids = running
        for child in self.close_row.get_children():
            self.close_row.remove(child)
        names = dict(APPS)
        for app_id in running:
            self.close_row.pack_start(self.button(
                f"✕ {names.get(app_id, app_id)}", self.action, "/api/close", {"app": app_id}, "",
                css="danger"), True, True, 0)
        if not running:
            self.close_row.pack_start(self.label("No apps open", "muted"), True, True, 0)
        else:
            self.close_row.pack_start(self.button("✕ Close all", self.action, "/api/close", {"app": "all"}, "",
                                                  css="danger"), True, True, 0)
        self.close_row.show_all()

    # ---- showing, hiding, moving ----
    def load_pos(self) -> list[int] | None:
        try:
            data = json.loads(STATE_FILE.read_text())
            return [int(data["x"]), int(data["y"])]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save_pos(self) -> None:
        try:
            CONFIG.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"x": self.pos[0], "y": self.pos[1]}) + "\n")
            tmp.replace(STATE_FILE)
        except OSError as err:
            log(f"couldn't save the panel's place ({err})")

    def place(self) -> None:
        """Put the window at self.pos, kept fully on the screen."""
        sw, sh = self.screen_size()
        child = self.stack.get_visible_child()
        size = child.get_preferred_size()[1] if child else None
        w, h = (size.width, size.height) if size else (200, 60)
        if self.pos is None:   # first time: top right corner, clear of the browser's own X
            self.pos = [sw - w - 40, 24]
        x = max(0, min(self.pos[0], sw - w))
        y = max(0, min(self.pos[1], sh - h))
        if self.layer:
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.LEFT, x)
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.TOP, y)
        else:
            self.win.move(x, y)
        self.win.resize(1, 1)   # shrink to what's showing
        self.shown_at = (x, y)
        if os.environ.get("PANEL_DEBUG"):
            log(f"place at {x},{y} (size {w}x{h}, screen {sw}x{sh})")

    def show_pill(self, *_) -> None:
        self.expanded = False
        self.stack.set_visible_child_name("pill")
        self.place()

    def show_card(self, *_) -> None:
        self.expanded = True
        self.used()
        self.stack.set_visible_child_name("card")
        self.fit()
        self.place()
        self.refresh(force=True)

    def on_signal(self) -> bool:
        GLib.idle_add(self.show_pill if self.expanded else self.show_card)
        return True

    def used(self, *_) -> None:
        self.last_use = time.monotonic()

    def on_any_motion(self, *_) -> bool:
        self.used()
        return False

    def on_press(self, widget, event) -> bool:
        if os.environ.get("PANEL_DEBUG"):
            log(f"press {event.button} {event.x_root:.0f},{event.y_root:.0f}")
        if event.button != 1:
            return False
        self.drag = {"x": event.x_root, "y": event.y_root, "moved": False, "busy": False,
                     "start": self.shown_at}
        return True

    def on_motion(self, widget, event) -> bool:
        d = self.drag
        if os.environ.get("PANEL_DEBUG"):
            log(f"motion {event.x_root:.0f},{event.y_root:.0f} drag={d}")
        self.used()
        if not d or d["busy"]:
            return False
        dx, dy = event.x_root - d["x"], event.y_root - d["y"]
        if not d["moved"] and abs(dx) < DRAG_PX and abs(dy) < DRAG_PX:
            return True
        d["moved"] = True
        # On the Wayland desktop the pointer is measured from the panel's own corner, and the
        # panel follows the pointer, so each step moves by how far the pointer got from where it
        # was pressed. (On X11 it is measured from the screen's corner.)
        x0, y0 = self.shown_at if self.layer else d["start"]
        self.pos = [int(x0 + dx), int(y0 + dy)]
        self.place()
        d["busy"] = True   # skip events until the desktop has moved the panel

        def ready():
            if self.drag:
                self.drag["busy"] = False
            return False
        GLib.timeout_add(40, ready)
        return True

    def on_release(self, event, on_click) -> bool:
        d, self.drag = self.drag, None
        if os.environ.get("PANEL_DEBUG"):
            log(f"release {event.button} moved={d and d['moved']}")
        if not d or event.button != 1:
            return False
        if d["moved"]:
            self.pos = list(self.shown_at)
            self.save_pos()
        elif on_click:
            on_click()
        return True

    # ---- clock, information ----
    def tick(self) -> bool:
        now = time.localtime()
        hhmm = time.strftime("%I:%M %p", now).lstrip("0")
        if hhmm != self.pill_clock.get_text():
            self.pill_clock.set_text(hhmm)
            if not self.expanded and hasattr(self, "shown_at"):
                GLib.idle_add(self.place)   # the time got wider or narrower: stay on screen
        self.clock.set_text(hhmm)
        self.date.set_text(time.strftime("%A, %B %d", now).replace(" 0", " "))
        if self.expanded and time.monotonic() - self.last_use > HIDE_AFTER_S and not self.drag:
            self.show_pill()
        return True

    def refresh(self, force: bool = False) -> bool:
        if (self.expanded or force) and not self.busy:
            self.busy = True
            threading.Thread(target=lambda: GLib.idle_add(self.show_info, gather()), daemon=True).start()
        return True

    def show_info(self, info: dict) -> bool:
        self.busy = False
        s = info["status"]
        playing = info["playing"]
        open_apps = [a for a in s.get("apps", []) if a.get("running")]
        if playing:
            state = {"Playing": "▶ Playing", "Paused": "❚❚ Paused"}.get(playing["status"], playing["status"])
            self.now.set_text(playing["title"])
            who = PLAYERS.get(playing["player"].split(".")[0].lower(), playing["player"].split(".")[0])
            self.now_sub.set_text(" · ".join(x for x in (state, playing["artist"], who) if x))
        elif open_apps:
            self.now.set_text(", ".join(a["name"] for a in open_apps) + " open")
            self.now_sub.set_text("Stremio and games don't say what's playing")
        else:
            self.now.set_text("Nothing playing")
            self.now_sub.set_text("Open an app below")
        bits = []
        vol = s.get("volume") or {}
        if vol.get("available"):
            bits.append("Volume muted" if vol.get("muted") else f"Volume {round(vol.get('level', 0) * 100)}%")
            self.mute_btn.set_label("Unmute" if vol.get("muted") else "Mute")
        if info["network"]:
            bits.append(info["network"])
        self.info.set_text("  ·  ".join(bits) if bits else (s.get("error") or ""))
        sysinfo, more = s.get("system") or {}, []
        if sysinfo.get("temp_c") is not None:
            more.append(f"Pi {round(sysinfo['temp_c'])}°C")
        if sysinfo.get("mem_free_mb") is not None:
            more.append(f"{sysinfo['mem_free_mb'] / 1024:.1f} GB memory free")
        if s.get("remote_url"):
            more.append("Phone remote " + s["remote_url"].rstrip("/").replace("http://", ""))
        self.info2.set_text("  ·  ".join(more))
        for lab in (self.now_sub, self.info, self.info2):
            lab.set_visible(bool(lab.get_text()))
        running = {a["id"] for a in open_apps}
        for app_id, b in self.app_btns.items():
            ctx = b.get_style_context()
            (ctx.add_class if app_id in running else ctx.remove_class)("open")
        # Brave holds both YouTube and YouTube Music: one Close button for it is enough.
        close = [a["id"] for a in open_apps]
        if "youtube" in close and "ytmusic" in close:
            close.remove("ytmusic")
        self.fill_close_row(close)
        level = (s.get("sofa") or {}).get("level", "off")
        for lvl, b in self.sofa_btns.items():
            ctx = b.get_style_context()
            (ctx.add_class if lvl == level else ctx.remove_class)("on")
        if self.expanded:
            self.fit()
            self.place()
        return False

    def say(self, text: str) -> bool:
        self.toast_id += 1
        tid = self.toast_id
        self.toast.set_text(text)
        self.toast.set_visible(bool(text))
        if text:
            GLib.timeout_add_seconds(4, lambda: self.toast_id == tid and self.say("") and False)
        if self.expanded:
            self.place()
        return False

    # ---- buttons ----
    def action(self, path: str, body: dict, doing: str = "") -> None:
        if doing:
            self.say(doing + "…")

        def work():
            res = hub(path, body)
            msg = res.get("message") or ("" if res.get("ok") else res.get("error", "That didn't work"))
            if msg:
                GLib.idle_add(self.say, msg)
            time.sleep(1.2)
            GLib.idle_add(self.refresh, True)
        threading.Thread(target=work, daemon=True).start()

    def key(self, name: str) -> None:
        self.action("/api/key", {"key": name})

    def media(self, name: str) -> None:
        self.action("/api/media", {"action": name})

    def volume(self, name: str) -> None:
        self.action("/api/volume", {"action": name})

    def sofa(self, level: str) -> None:
        self.action("/api/sofa", {"level": level}, "Changing the writing size")


def main() -> None:
    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
        log("No desktop to show the panel on (WAYLAND_DISPLAY isn't set)")
        sys.exit(1)
    if not Gtk.init_check(sys.argv)[0]:
        log("Couldn't open the desktop's display")
        sys.exit(1)
    Panel()
    Gtk.main()


if __name__ == "__main__":
    main()
