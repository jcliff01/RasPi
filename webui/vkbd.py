"""A tiny Wayland virtual keyboard (zwp_virtual_keyboard_v1), in pure Python, for the TV Hub.

Why not wtype: wtype makes up its own keymap and gives each character the next free keycode
from 9 upwards. Chromium-based apps (Brave, Spotify in Chromium, the TV home screen, Stremio)
read the raw keycode as a physical key, so text arrives mangled or not at all: keycode 9 is
Escape, 22 is Backspace, 23 is Tab, and so on (see github.com/atx/wtype/issues/71).

This sends a standard US keyboard layout once and then real keycodes, exactly like a USB
keyboard would, so every app understands it. Characters a US keyboard can't type are
simplified (é -> e, curly quotes -> straight) or skipped.

One connection to the compositor (labwc) is kept open and reopened if it drops.
"""
from __future__ import annotations

import array
import os
import socket
import struct
import threading
import time
import unicodedata
from pathlib import Path

# The compositor compiles this using its own XKB data; apps then get the full keymap.
KEYMAP = """xkb_keymap {
  xkb_keycodes { include "evdev+aliases(qwerty)" };
  xkb_types { include "complete" };
  xkb_compat { include "complete" };
  xkb_symbols { include "pc+us+inet(evdev)" };
  xkb_geometry { include "pc(pc105)" };
};
"""

# Linux evdev key codes (input-event-codes.h)
CODES = {
    "Escape": 1, "BackSpace": 14, "Tab": 15, "Return": 28, "Control_L": 29, "Shift_L": 42,
    "Alt_L": 56, "space": 57, "Super_L": 125, "Delete": 111, "Insert": 110,
    "Home": 102, "Up": 103, "Prior": 104, "Left": 105, "Right": 106, "End": 107, "Down": 108,
    "Next": 109, "XF86Back": 158, "XF86Forward": 159, "XF86AudioPlay": 164,
    "XF86AudioNext": 163, "XF86AudioPrev": 165, "XF86AudioMute": 113,
    "XF86AudioLowerVolume": 114, "XF86AudioRaiseVolume": 115, "Menu": 127,
    **{f"F{i}": 58 + i for i in range(1, 11)}, "F11": 87, "F12": 88,
}
MODS = {"shift": ("Shift_L", 1), "ctrl": ("Control_L", 4), "alt": ("Alt_L", 8), "super": ("Super_L", 64)}

CHARS: dict[str, tuple[int, bool]] = {}   # character -> (key code, needs Shift)
for codes, plain, shifted in (
        (range(2, 14), "1234567890-=", "!@#$%^&*()_+"),
        (range(16, 28), "qwertyuiop[]", "QWERTYUIOP{}"),
        (range(30, 42), "asdfghjkl;'`", 'ASDFGHJKL:"~'),
        ([43], "\\", "|"),
        (range(44, 54), "zxcvbnm,./", "ZXCVBNM<>?")):
    for code, a, b in zip(codes, plain, shifted):
        CHARS[a] = (code, False)
        CHARS[b] = (code, True)
CHARS[" "] = (57, False)
for name, code in CODES.items():
    if len(name) == 1:
        CHARS[name] = (code, False)
for letter in "abcdefghijklmnopqrstuvwxyz":
    CODES[letter] = CHARS[letter][0]
for ch, (code, shift) in list(CHARS.items()):
    if not shift and ch not in CODES:
        CODES[ch] = code

SIMPLER = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
           "…": "...", " ": " ", "ß": "ss", "æ": "ae", "ø": "o", "œ": "oe"}


def simplify(text: str) -> str:
    """Make text typeable on a US keyboard: drop accents, straighten quotes, skip the rest."""
    out = []
    for ch in text:
        if ch in CHARS:
            out.append(ch)
        elif ch in SIMPLER:
            out.append(SIMPLER[ch])
        else:
            base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            out.append("".join(c for c in base if c in CHARS))
    return "".join(out)


class WaylandError(Exception):
    pass


class VirtualKeyboard:
    def __init__(self, runtime_dir: str, display: str):
        self.path = str(Path(runtime_dir) / display)
        self.sock: socket.socket | None = None
        self.next_id = 2
        self.lock = threading.Lock()
        self.buf = b""

    # ---- wire protocol ----
    def _new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    @staticmethod
    def _string(s: str) -> bytes:
        data = s.encode() + b"\0"
        return struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)

    def _send(self, obj: int, opcode: int, payload: bytes = b"", fds: list[int] | None = None) -> None:
        msg = struct.pack("=II", obj, ((8 + len(payload)) << 16) | opcode) + payload
        if fds:
            self.sock.sendmsg([msg], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))])
        else:
            self.sock.sendall(msg)

    def _read_events(self, until_callback: int | None = None, timeout: float = 3.0) -> list:
        """Read events; stop when the given wl_callback is done. Returns (obj, opcode, payload)."""
        events = []
        deadline = time.monotonic() + timeout
        while True:
            while len(self.buf) >= 8:
                obj, word = struct.unpack_from("=II", self.buf)
                size, opcode = word >> 16, word & 0xFFFF
                if size < 8 or len(self.buf) < size:
                    break
                payload, self.buf = self.buf[8:size], self.buf[size:]
                if obj == 1 and opcode == 0:   # wl_display.error
                    _, code = struct.unpack_from("=II", payload)
                    n = struct.unpack_from("=I", payload, 8)[0]
                    raise WaylandError(f"compositor error {code}: {payload[12:12 + n - 1].decode(errors='replace')}")
                events.append((obj, opcode, payload))
                if until_callback is not None and obj == until_callback and opcode == 0:
                    return events
            if until_callback is None:
                return events
            left = deadline - time.monotonic()
            if left <= 0:
                raise WaylandError("the compositor didn't answer")
            self.sock.settimeout(left)
            chunk = self.sock.recv(65536)
            if not chunk:
                raise WaylandError("the compositor closed the connection")
            self.buf += chunk

    def _roundtrip(self) -> list:
        cb = self._new_id()
        self._send(1, 0, struct.pack("=I", cb))   # wl_display.sync
        return self._read_events(until_callback=cb)

    # ---- setup ----
    def connect(self) -> None:
        self.close()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(3)
        self.sock.connect(self.path)
        self.next_id, self.buf = 1, b""
        registry = self._new_id()
        self._send(1, 1, struct.pack("=I", registry))   # wl_display.get_registry
        globals_ = {}
        for obj, opcode, payload in self._roundtrip():
            if obj == registry and opcode == 0:
                name = struct.unpack_from("=I", payload)[0]
                n = struct.unpack_from("=I", payload, 4)[0]
                iface = payload[8:8 + n - 1].decode()
                version = struct.unpack_from("=I", payload, 8 + n + (-n % 4))[0]
                globals_.setdefault(iface, (name, version))
        if "zwp_virtual_keyboard_manager_v1" not in globals_ or "wl_seat" not in globals_:
            raise WaylandError("this desktop doesn't offer a virtual keyboard")

        def bind(iface: str, version: int) -> int:
            new = self._new_id()
            self._send(registry, 0, struct.pack("=I", globals_[iface][0]) + self._string(iface)
                       + struct.pack("=II", version, new))
            return new

        seat = bind("wl_seat", 1)
        manager = bind("zwp_virtual_keyboard_manager_v1", 1)
        self.kbd = self._new_id()
        self._send(manager, 0, struct.pack("=II", seat, self.kbd))   # create_virtual_keyboard
        data = KEYMAP.encode() + b"\0"
        fd = os.memfd_create("tvhub-keymap", os.MFD_CLOEXEC)
        try:
            os.write(fd, data)
            self._send(self.kbd, 0, struct.pack("=II", 1, len(data)), fds=[fd])   # keymap, XKB_V1
        finally:
            os.close(fd)
        self._roundtrip()   # raises if the compositor rejected the keymap

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    # ---- typing ----
    def _key(self, code: int, pressed: bool) -> None:
        t = int(time.monotonic() * 1000) & 0xFFFFFFFF
        self._send(self.kbd, 1, struct.pack("=III", t, code, 1 if pressed else 0))

    def _mods(self, mask: int) -> None:
        self._send(self.kbd, 2, struct.pack("=IIII", mask, 0, 0, 0))

    def _tap(self, code: int, mods: list[str], delay: float) -> None:
        mask = 0
        for m in mods:
            self._key(CODES[MODS[m][0]], True)
            mask |= MODS[m][1]
        if mods:
            self._mods(mask)
        self._key(code, True)
        self._key(code, False)
        for m in reversed(mods):
            self._key(CODES[MODS[m][0]], False)
        if mods:
            self._mods(0)
        if delay:
            time.sleep(delay)

    def _run(self, steps: list[tuple[int, list[str]]], delay: float) -> None:
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.sock is None:
                        self.connect()
                    for code, mods in steps:
                        self._tap(code, mods, delay)
                    self._roundtrip()   # make sure it all arrived
                    return
                except (OSError, WaylandError, struct.error) as err:
                    self.close()
                    if attempt == 2:
                        raise WaylandError(str(err)) from err

    def press(self, key: str, times: int = 1) -> None:
        """key: a name like "Return", "ctrl+c", "shift+Tab", or a single character."""
        *mods, name = key.split("+") if len(key) > 1 else [key]
        if name not in CODES or any(m not in MODS for m in mods):
            raise WaylandError(f"unknown key {key}")
        self._run([(CODES[name], mods)] * times, 0.004 if times > 1 else 0)

    def type(self, text: str, delay: float = 0.006) -> str:
        """Type text; returns what was actually typed (after simplify)."""
        text = simplify(text)
        steps = [(CHARS[ch][0], ["shift"] if CHARS[ch][1] else []) for ch in text]
        if steps:
            self._run(steps, delay)
        return text
