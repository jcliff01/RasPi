"""Fit the TV's open windows to the screen again after sofa mode changes its size.

When sofa mode makes everything bigger, the screen acts smaller (a 1080p TV at "bigger" acts
like 960 x 540). Full-screen windows follow by themselves, but ordinary windows keep their old
size and hang off the edge of the screen, and some apps don't notice that maximized changed.
This tells the desktop (labwc), through the standard "foreign toplevel" protocol that
`wlrctl toplevel` also uses:

  - full-screen windows: leave them alone (the desktop resizes them; touching them would take
    a YouTube video out of full screen),
  - maximized windows: un-maximize and maximize again, so they take the new size (labwc
    doesn't always resize them itself, for example when the screen gets bigger again),
  - other windows (not minimized): maximize, so they fill the new, smaller screen.

Pure Python like vkbd.py, so nothing extra to install. Used by display.py.
"""
from __future__ import annotations

import struct
import time

import vkbd

MAXIMIZED, MINIMIZED, ACTIVATED, FULLSCREEN = 0, 1, 2, 3
MANAGER = "zwlr_foreign_toplevel_manager_v1"


class Windows(vkbd.VirtualKeyboard):
    """A short-lived connection that lists windows and asks the desktop to resize them.
    It reuses the virtual keyboard's Wayland wire code; it never sends a key."""

    def connect(self) -> None:   # replaces the keyboard setup: bind only the window manager
        import socket
        self.close()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(3)
        self.sock.connect(self.path)
        self.next_id, self.buf = 1, b""
        registry = self._new_id()
        self._send(1, 1, struct.pack("=I", registry))   # wl_display.get_registry
        found = None
        for obj, opcode, payload in self._roundtrip():
            if obj == registry and opcode == 0:
                name = struct.unpack_from("=I", payload)[0]
                n = struct.unpack_from("=I", payload, 4)[0]
                iface = payload[8:8 + n - 1].decode()
                version = struct.unpack_from("=I", payload, 8 + n + (-n % 4))[0]
                if iface == MANAGER:
                    found = (name, version)
        if not found:
            raise vkbd.WaylandError("this desktop doesn't let programs manage windows")
        self.manager = self._new_id()
        version = min(3, found[1])
        self._send(registry, 0, struct.pack("=I", found[0]) + self._string(MANAGER)
                   + struct.pack("=II", version, self.manager))
        self.version = version

    def list(self) -> list[dict]:
        """Every open window: id, title, app_id and states (maximized, fullscreen, ...)."""
        wins: dict[int, dict] = {}
        for _ in range(3):   # the window list arrives first, then each window's details
            for obj, opcode, payload in self._roundtrip():
                if obj == self.manager and opcode == 0:          # toplevel(new handle)
                    wins[struct.unpack_from("=I", payload)[0]] = {"title": "", "app_id": "", "states": set()}
                elif obj in wins:
                    w = wins[obj]
                    if opcode in (0, 1):                         # title, app_id
                        n = struct.unpack_from("=I", payload)[0]
                        w["title" if opcode == 0 else "app_id"] = payload[4:4 + n - 1].decode(errors="replace")
                    elif opcode == 4:                            # state(array of uint)
                        n = struct.unpack_from("=I", payload)[0]
                        w["states"] = set(struct.unpack_from(f"={n // 4}I", payload, 4))
                    elif opcode == 6:                            # closed
                        w["closed"] = True
        return [{"id": i, **w} for i, w in wins.items() if not w.get("closed")]

    def refit(self, log=print) -> int:
        """Fit every window to the screen again. Returns how many windows were changed."""
        changed = 0
        wins = self.list()
        for w in wins:
            states, name = w["states"], w["app_id"] or w["title"] or "a window"
            if FULLSCREEN in states or MINIMIZED in states:
                continue
            # Un-maximize first even when the window isn't reported as maximized: some labwc
            # versions don't report it, and maximizing a maximized window does nothing at all.
            self._send(w["id"], 1)                               # unset_maximized
            self._roundtrip()
            time.sleep(0.15)
            self._send(w["id"], 0)                               # set_maximized
            self._roundtrip()
            log(f"sofa mode: fitted {name} to the screen")
            changed += 1
        for w in wins:
            self._send(w["id"], 7)                               # destroy our handle
        self._send(self.manager, 0)                              # stop
        self._roundtrip()
        return changed


def refit(runtime_dir: str, display: str, log=print) -> int:
    """Connect, fit every window to the screen, disconnect. Raises vkbd.WaylandError."""
    w = Windows(runtime_dir, display)
    try:
        w.connect()
        return w.refit(log)
    except OSError as err:
        raise vkbd.WaylandError(str(err))
    finally:
        w.close()


if __name__ == "__main__":   # manual check: python3 windows.py [--refit]
    import os
    import sys
    rt, wl = os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    if "--refit" in sys.argv:
        print(refit(rt, wl), "window(s) fitted")
    else:
        c = Windows(rt, wl)
        c.connect()
        for w in c.list():
            print(w["app_id"], "|", w["title"], "|", sorted(w["states"]))
        c.close()
