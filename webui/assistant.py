"""Voice assistant for the TV Hub (step 1.15): the phone app talks to Claude Code on this Pi.

The phone turns speech into text (Android's own speech recognition) and reads the reply out
loud; this module only ever sees text. It runs `claude -p` (Claude Code, already signed in on
the Pi as cliff), so no API key is stored anywhere, and usage counts against that sign-in.

What Claude may do from here (enforced by Claude Code's permission rules, not by the prompt):
  - run `python3 <repo>/webui/tvctl.py ...` (open/close apps, volume, keys, typing, links)
  - search the web, and read files in its own folder (~/.config/tv-hub/assistant)
  - nothing else: other commands, file edits and settings are refused automatically,
    because `claude -p` can't ask anyone for permission. No MCP servers, no user settings.
One question at a time; each paired phone has its own conversation (forgotten on restart).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TVCTL = HERE / "tvctl.py"
MODEL = os.environ.get("TVHUB_CLAUDE_MODEL", "sonnet")   # quick enough for talking
TIMEOUT_S = int(os.environ.get("TVHUB_CLAUDE_TIMEOUT", "120"))
MAX_TEXT = 1000
MAX_TURNS = "10"

_lock = threading.Lock()
_sessions: dict[str, tuple[str, float]] = {}   # device key -> (Claude session id, last used)
SESSION_IDLE_S = 30 * 60                         # a new conversation after 30 quiet minutes


class AssistantError(Exception):
    """A problem to show the person in plain words."""


def claude_path() -> str | None:
    extra = [str(Path.home() / ".local/bin"), "/usr/local/bin", "/usr/bin"]
    return shutil.which("claude", path=os.pathsep.join([os.environ.get("PATH", "")] + extra))


def state() -> dict:
    path = claude_path()
    return {"available": bool(path), "busy": _lock.locked(),
            "reason": "" if path else "Claude Code isn't installed on the Pi."}


def system_prompt(hostname: str) -> str:
    return f"""You are the voice assistant of {hostname}, the family's TV computer (a Raspberry Pi 5
plugged into the living-room TV). Family members talk to you from their phones; your replies are
shown on the phone and read aloud.

How to answer:
- One to three short, friendly sentences in plain words. No markdown, lists, tables, code, links
  or emojis, because the text is spoken.
- Answer in the language you were spoken to in.
- If the speech-to-text looks garbled, make your best guess, and ask only if you really can't tell.

Controlling the TV: run `python3 {TVCTL} <command>` with Bash. Commands:
  status | open <stremio|youtube|ytmusic|spotify|retroarch> | close <app|all>
  volume <up|down|mute> [1-10] | media <play-pause|next|previous>
  key <up|down|left|right|ok|esc|back|backspace|space|tab|fullscreen|home|end|pageup|pagedown>
  type "<text>" [--enter] | link <YouTube, YouTube Music or Spotify URL>
  search-youtube "<words>" | home <show|hide>
  sofa <off|big|bigger>   (sofa mode: bigger writing on the whole TV; "can't read it" means big)
Run `status` first when you need to know what's open. "YouTube Music" is ytmusic. To play a
song or video, search-youtube or open a link. Do what was asked, then say briefly what you did.

Limits: you can only use that TV command, web search, and the files in your own folder. You
can't install software, change settings, restart the Pi, or read other files. If asked, say Jake
can do that with Claude in PuTTY. Never type passwords. Time now: {time.strftime("%A %d %B %Y, %H:%M %Z")}.
"""


def ask(device: str, text: str, hostname: str, workdir: Path, new_chat: bool = False,
        dry_run: bool = False, log=print) -> dict:
    text = "".join(ch for ch in str(text) if ch.isprintable() or ch == "\n").strip()
    if not text:
        raise AssistantError("I didn't catch that. Try again.")
    if len(text) > MAX_TEXT:
        raise AssistantError("That's a bit long. Try saying it in a shorter way.")
    if dry_run:
        return {"reply": f"Test mode: I heard \"{text}\".", "seconds": 0}
    claude = claude_path()
    if not claude:
        raise AssistantError("Claude Code isn't installed on the Pi.")
    if not _lock.acquire(blocking=False):
        raise AssistantError("I'm still answering the last question. One moment.")
    try:
        workdir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for key, (_, used) in list(_sessions.items()):
            if now - used > SESSION_IDLE_S:
                del _sessions[key]
        if new_chat:
            _sessions.pop(device, None)
        allowed = [f"Bash(python3 {TVCTL}:*)", f"Bash(python3 {TVCTL} *)", "WebSearch"]
        argv = [claude, "-p", text, "--output-format", "json", "--model", MODEL,
                "--max-turns", MAX_TURNS, "--permission-mode", "default",
                "--setting-sources", "project", "--strict-mcp-config",
                "--tools", "Bash,Read,Glob,Grep,WebSearch",
                "--allowedTools", *allowed,
                "--append-system-prompt", system_prompt(hostname)]
        previous = _sessions.get(device)
        if previous:
            argv += ["--resume", previous[0]]
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join([str(Path(claude).parent), env.get("PATH", "/usr/bin:/bin")])
        env.pop("ANTHROPIC_API_KEY", None)   # use the Pi's Claude sign-in, never a stray key
        start = time.monotonic()
        log(f"assistant: asking Claude ({len(text)} characters, {'new' if not previous else 'same'} chat)")
        proc = subprocess.Popen(argv, cwd=workdir, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        try:
            out, err = proc.communicate(timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.communicate()
            raise AssistantError("That took too long. Try a simpler question.")
        seconds = round(time.monotonic() - start, 1)
        try:
            result = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        except ValueError:
            result = {}
        reply = str(result.get("result") or "").strip()
        if proc.returncode != 0 or result.get("is_error") or not reply:
            _sessions.pop(device, None)   # start fresh next time
            detail = (reply or err or out).strip().replace("\n", " ")[:300]
            log(f"assistant: Claude failed (exit {proc.returncode}, {seconds}s): {detail}")
            if "login" in detail.lower() or "auth" in detail.lower():
                raise AssistantError("Claude on the Pi needs to sign in again. Ask Jake.")
            if result.get("subtype") == "error_max_turns":
                raise AssistantError("That needed too many steps. Try asking for one thing at a time.")
            raise AssistantError("Claude couldn't answer just now. Try again in a minute.")
        if result.get("session_id"):
            _sessions[device] = (str(result["session_id"]), time.time())
        log(f"assistant: answered in {seconds}s")
        return {"reply": reply, "seconds": seconds}
    finally:
        _lock.release()
