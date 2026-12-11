#!/usr/bin/env python3
"""Control the TV from the command line, through the TV Hub running on this Pi.

The voice assistant (step 1.15) may run only this program, so it can control the TV but
nothing else. It talks to the hub on localhost, which can only do the hub's fixed actions.

  python3 tvctl.py status                     what's open, volume, temperature (JSON)
  python3 tvctl.py open stremio|youtube|ytmusic|spotify|retroarch
  python3 tvctl.py close stremio|youtube|ytmusic|spotify|retroarch|all
  python3 tvctl.py volume up|down|mute [times]    times = 1-10 steps of 5%
  python3 tvctl.py media play-pause|next|previous
  python3 tvctl.py key up|down|left|right|ok|esc|back|backspace|space|tab|fullscreen|home|end|pageup|pagedown
  python3 tvctl.py type "some text" [--enter]
  python3 tvctl.py link https://www.youtube.com/watch?v=...   (YouTube, YouTube Music, Spotify only)
  python3 tvctl.py search-youtube "words"       open a YouTube search on the TV
  python3 tvctl.py home show|hide               the TV's home screen
  python3 tvctl.py sofa off|big|bigger          sofa mode: everything on the TV bigger
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import quote_plus

BASE = f"http://127.0.0.1:{os.environ.get('TVHUB_PORT', '8080')}"


def call(path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json", "X-TV-Hub": "1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.load(res)
    except urllib.error.HTTPError as err:
        try:
            return json.load(err)
        except ValueError:
            return {"ok": False, "error": f"HTTP {err.code}"}
    except OSError as err:
        return {"ok": False, "error": f"The TV Hub isn't answering ({err})."}


def done(res: dict) -> None:
    if res.get("ok", True):
        print(res.get("message") or "Done")
        sys.exit(0)
    print("Failed: " + str(res.get("error")), file=sys.stderr)
    sys.exit(1)


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    arg = args[0] if args else ""
    if cmd == "status":
        s = call("/api/status")
        if "apps" not in s:
            done(s)
        short = {
            "open_apps": [a["name"] for a in s["apps"] if a.get("running")],
            "installed_apps": {a["id"]: a["name"] for a in s["apps"] if a.get("installed")},
            "volume": s.get("volume"),
            "home_screen_open": s.get("home_screen", {}).get("open"),
            "system": s.get("system"),
        }
        print(json.dumps(short, indent=1))
    elif cmd == "open":
        done(call("/api/launch", {"app": arg}))
    elif cmd == "close":
        done(call("/api/close", {"app": arg}))
    elif cmd == "volume":
        times = max(1, min(10, int(args[1]))) if len(args) > 1 and args[1].isdigit() else 1
        res = {}
        for _ in range(1 if arg == "mute" else times):
            res = call("/api/volume", {"action": arg})
            if not res.get("ok"):
                break
        done(res)
    elif cmd == "media":
        done(call("/api/media", {"action": arg}))
    elif cmd == "key":
        done(call("/api/key", {"key": arg}))
    elif cmd == "type":
        done(call("/api/text", {"text": arg, "enter": "--enter" in args[1:]}))
    elif cmd == "link":
        done(call("/api/open-link", {"url": arg}))
    elif cmd == "search-youtube":
        words = " ".join(args).strip()
        if not words:
            done({"ok": False, "error": "Say what to search for."})
        done(call("/api/open-link", {"url": "https://www.youtube.com/results?search_query=" + quote_plus(words)}))
    elif cmd == "home":
        done(call("/api/home-screen", {"action": arg}))
    elif cmd == "sofa":
        done(call("/api/sofa", {"level": arg or "big"}))
    else:
        done({"ok": False, "error": f"Unknown command '{cmd}'. Run with --help."})


if __name__ == "__main__":
    main(sys.argv[1:])
