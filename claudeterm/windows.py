"""Open another claudeterm window (macOS): in Claudeterm.app, Terminal or iTerm2."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

APP_PATHS = [Path("/Applications/Claudeterm.app"), Path.home() / "Applications/Claudeterm.app"]


def _claudeterm_cmd(folder: str, args: list[str]) -> str:
    exe = [sys.executable, "-m", "claudeterm", *args]
    return f"cd {shlex.quote(folder)} && exec " + " ".join(shlex.quote(a) for a in exe)


def _osascript(script: str) -> bool:
    try:
        return subprocess.run(["osascript", "-e", script], capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _as_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def open_cloud_window(folder: str, session_id: str | None = None) -> str | None:
    """Open a new window running `claudeterm --cloud [id]`. Returns where it opened, or None."""
    if sys.platform != "darwin":
        return None
    term = os.environ.get("TERM_PROGRAM", "")
    in_app = os.environ.get("CLAUDETERM_APP") == "1"
    app = next((p for p in APP_PATHS if p.exists()), None)

    if in_app or (app and term not in ("Apple_Terminal", "iTerm.app")):
        query = {"folder": folder}
        if session_id:
            query["session"] = session_id
        url = "claudeterm://cloud?" + urlencode(query)
        try:
            if subprocess.run(["open", url], capture_output=True, timeout=15).returncode == 0:
                return "a new claudeterm window"
        except (OSError, subprocess.TimeoutExpired):
            pass

    cmd = _claudeterm_cmd(folder, ["--cloud", session_id] if session_id else ["--cloud"])
    if term == "iTerm.app":
        ok = _osascript(
            'tell application "iTerm2" to create window with default profile command '
            + _as_str("/bin/zsh -lc " + shlex.quote(cmd))
        )
        if ok:
            return "a new iTerm window"
    # Terminal.app is always there; it's also the fallback when the app's URL scheme isn't registered yet.
    if _osascript(f'tell application "Terminal" to do script {_as_str(cmd)}'):
        _osascript('tell application "Terminal" to activate')
        return "a new Terminal window"
    return None
