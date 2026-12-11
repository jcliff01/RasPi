"""Sofa mode: make everything on the TV bigger, readable from the sofa.

It changes the screen's scale on the Wayland desktop (labwc) with `wlr-randr`, the same thing
Raspberry Pi OS's Screen Configuration tool does. Every app grows with it: the desktop, menus,
Brave, Stremio, RetroArch and the TV Hub's own home screen. Turning it off puts back the scale
the screen had before.

Levels are worked out from the screen's resolution, so a 1080p TV and a 4K TV end up looking
the same: "big" makes the screen as wide as 1280 dots, "bigger" as wide as 960.
The choice is kept in ~/.config/tv-hub/sofa.json, and the hub puts it back after a reboot,
a TV unplug or a desktop restart (it checks every 15 seconds).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

LEVELS = {"off": None, "big": 1280, "bigger": 960}   # level -> width the screen should act as
LABELS = {"off": "Off", "big": "Big", "bigger": "Bigger"}
CHECK_EVERY = 15


class DisplayError(Exception):
    pass


def outputs(env: dict) -> list[dict]:
    """The screens the desktop knows about: name, on/off, current mode width, scale."""
    if not shutil.which("wlr-randr"):
        raise DisplayError("Sofa mode needs wlr-randr (step 1.14 installs it).")
    if not env.get("WAYLAND_DISPLAY"):
        raise DisplayError("Sofa mode works on the Pi's normal (Wayland) desktop, which isn't running.")
    try:
        r = subprocess.run(["wlr-randr"], capture_output=True, text=True, timeout=5, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise DisplayError(f"Couldn't ask the desktop about the screen ({err}).")
    if r.returncode != 0:
        raise DisplayError("Couldn't ask the desktop about the screen. Is the Pi's desktop showing?")
    found, cur = [], None
    for line in r.stdout.splitlines():
        if line and not line[0].isspace():                 # 'HDMI-A-1 "Samsung ..."'
            cur = {"name": line.split()[0], "enabled": True, "width": 0, "height": 0, "scale": 1.0}
            found.append(cur)
        elif cur is not None:
            s = line.strip()
            if s.startswith("Enabled:"):
                cur["enabled"] = s.split(":", 1)[1].strip() == "yes"
            elif s.startswith("Scale:"):
                try:
                    cur["scale"] = float(s.split(":", 1)[1])
                except ValueError:
                    pass
            elif "current" in s:
                m = re.match(r"(\d+)x(\d+) px", s)
                if m:
                    cur["width"], cur["height"] = int(m[1]), int(m[2])
    return [o for o in found if o["enabled"] and o["width"]]


def target_scale(level: str, width: int, normal: float) -> float:
    """Scale for a level, in quarter steps, always at least a quarter bigger than normal."""
    goal = LEVELS[level]
    if not goal:
        return normal
    scale = round(width / goal * 4) / 4
    return max(scale, normal + 0.25 if level == "big" else normal + 0.5)


def set_scale(env: dict, name: str, scale: float) -> None:
    try:
        r = subprocess.run(["wlr-randr", "--output", name, "--scale", f"{scale:g}"],
                           capture_output=True, text=True, timeout=10, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise DisplayError(f"The screen didn't change ({err}).")
    if r.returncode != 0:
        raise DisplayError("The desktop refused the new size: " + (r.stderr.strip() or "no reason given")[:200])


class Sofa:
    """Remembers the level and the screen's normal scale, and applies them."""

    def __init__(self, path: Path, log=print, dry_run: bool = False):
        self.path, self.log, self.dry_run = path, log, dry_run
        self.lock = threading.Lock()
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            data = {}
        self.level = data.get("level") if data.get("level") in LEVELS else "off"
        self.normal = {k: float(v) for k, v in (data.get("normal") or {}).items()
                       if isinstance(v, (int, float)) and 0.5 <= v <= 4}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"level": self.level, "normal": self.normal}) + "\n")
        tmp.replace(self.path)

    def state(self) -> dict:
        return {"level": self.level, "levels": list(LEVELS), "factor": self._factor()}

    def _factor(self) -> float:
        # How much bigger text is than normal; the TV home screen uses it for its own text,
        # because that page sizes itself to the screen and would otherwise not grow.
        return {"off": 1.0, "big": 1.5, "bigger": 2.0}[self.level]

    def set(self, env: dict, level: str) -> str:
        with self.lock:
            return self._set(env, level)

    def _set(self, env: dict, level: str) -> str:
        if level not in LEVELS:
            raise DisplayError("Pick off, big or bigger.")
        if self.dry_run:
            self.level = level
            self.save()
            self.log(f"sofa mode: {level} (dry run)")
            return self.message()
        screens = outputs(env)
        if not screens:
            raise DisplayError("No screen is switched on. Is the TV on and plugged in?")
        if level != "off":
            for o in screens:   # remember the normal size before the first change
                if self.level == "off" or o["name"] not in self.normal:
                    self.normal[o["name"]] = o["scale"]
        self.level = level
        self.save()
        self.apply(env, screens)
        self.log(f"sofa mode: {level}")
        return self.message()

    def message(self) -> str:
        if self.level == "off":
            return "Sofa mode off: normal size on the TV"
        return f"Sofa mode {LABELS[self.level].lower()}: everything on the TV is bigger"

    def apply(self, env: dict, screens: list[dict] | None = None) -> bool:
        """Make the screens match the chosen level. Returns True if something changed."""
        if self.dry_run:
            return False
        if screens is None:
            screens = outputs(env)
        changed = False
        for o in screens:
            normal = self.normal.get(o["name"], 1.0)
            want = target_scale(self.level, o["width"], normal)
            if abs(o["scale"] - want) > 0.01:
                set_scale(env, o["name"], want)
                self.log(f"sofa mode: {o['name']} {o['width']}x{o['height']} scale {o['scale']:g} -> {want:g}")
                changed = True
        if self.level == "off":
            self.normal = {}   # back to normal: forget it, so a later change in Screen Configuration counts
            self.save()
        return changed

    def keep_applied(self, env_fn, stop) -> None:
        """Thread: put sofa mode back after a reboot, TV re-plug or desktop restart."""
        while not stop.wait(CHECK_EVERY):
            if self.level == "off":
                continue
            try:
                with self.lock:
                    if self.level != "off":
                        self.apply(env_fn())
            except DisplayError:
                pass   # desktop not up yet, or TV off: try again later
