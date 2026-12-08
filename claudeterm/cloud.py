"""Claude Code cloud sessions, driven through the `claude` CLI's supported commands.

What the CLI supports (Claude Code 2.1.3xx):
  * `claude --cloud "<task>"`              starts a new cloud session. Interactive only, so we run it
                                           on a hidden pseudo-terminal and read the session id it prints.
  * `claude -p --cloud <id> --output-format json`
                                           sends a follow-up message. It returns as soon as the message
                                           is delivered: the CLI has no headless way to read replies.
  * `claude --teleport <id>`               pulls a cloud session down into a local session.

Replies are read on claude.ai/code (or after a teleport). We keep a small local list of the cloud
sessions claudeterm started or attached to, at ~/.config/claudeterm/cloud_sessions.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import pty
import re
import select
import shutil
import signal
import struct
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from claudeterm.config import CONFIG_DIR

STORE_PATH = CONFIG_DIR / "cloud_sessions.json"
SESSION_RE = re.compile(r"\b((?:session|cse)_[A-Za-z0-9]{8,})\b")
URL_RE = re.compile(r"https://claude\.ai/code/\S+")


class CloudError(Exception):
    pass


class NeedsTrust(CloudError):
    """Claude Code wants the user to trust this folder before it starts a cloud session from it."""


def claude_bin() -> str:
    """The user's own Claude Code CLI, falling back to the one the Agent SDK bundles."""
    found = shutil.which("claude")
    if found:
        return found
    for p in (Path.home() / ".local/bin/claude", Path.home() / ".claude/local/claude"):
        if p.exists():
            return str(p)
    try:
        import claude_agent_sdk

        bundled = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
        if bundled.exists():
            return str(bundled)
    except Exception:
        pass
    raise CloudError("Claude Code CLI not found. Install it (npm install -g @anthropic-ai/claude-code) and run `claude` once to log in.")


def parse_ref(text: str) -> str | None:
    """A cloud session id from an id or a claude.ai/code URL."""
    m = SESSION_RE.search(text or "")
    return m.group(1) if m else None


def session_url(session_id: str) -> str:
    return f"https://claude.ai/code/{session_id}"


# ---------------------------------------------------------------------------
# Local list of cloud sessions
# ---------------------------------------------------------------------------


@dataclass
class CloudSession:
    id: str
    title: str = ""
    url: str = ""
    cwd: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    note: str = ""  # e.g. "this folder is not a git repository, so the session starts empty"
    sent: list[dict[str, Any]] = field(default_factory=list)  # {"text", "at"}

    @property
    def link(self) -> str:
        return self.url or session_url(self.id)


class CloudStore:
    def __init__(self, path: Path = STORE_PATH) -> None:
        self.path = path
        self.sessions: dict[str, CloudSession] = {}
        self.load()

    def load(self) -> None:
        try:
            rows = json.loads(self.path.read_text())
        except (OSError, ValueError):
            rows = []
        self.sessions = {}
        for r in rows if isinstance(rows, list) else []:
            try:
                s = CloudSession(**{k: v for k, v in r.items() if k in CloudSession.__dataclass_fields__})
                self.sessions[s.id] = s
            except TypeError:
                continue

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps([asdict(s) for s in self.sessions.values()], indent=2))
            tmp.replace(self.path)
        except OSError:
            pass

    def upsert(self, s: CloudSession) -> CloudSession:
        self.sessions[s.id] = s
        self.save()
        return s

    def get(self, session_id: str) -> CloudSession | None:
        return self.sessions.get(session_id)

    def remove(self, session_id: str) -> None:
        if self.sessions.pop(session_id, None):
            self.save()

    def recent(self) -> list[CloudSession]:
        return sorted(self.sessions.values(), key=lambda s: s.updated, reverse=True)


# ---------------------------------------------------------------------------
# Starting a session: `claude --cloud "<task>"` on a hidden terminal
# ---------------------------------------------------------------------------

COLS, ROWS = 140, 50
# Compared with all whitespace removed: the CLI's dialogs position words with cursor moves, not spaces.
TRUST_MARKERS = ("trustthisfolder", "Quicksafetycheck", "Doyoutrust")


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _reap(pid: int) -> None:
    """Stop the child: SIGTERM, then SIGKILL if it hasn't gone within 2 seconds."""
    for sig, grace in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 2.0)):
        try:
            if os.waitpid(pid, os.WNOHANG)[0]:
                return
            os.kill(pid, sig)
        except (ProcessLookupError, ChildProcessError):
            return
        end = time.monotonic() + grace
        while time.monotonic() < end:
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
            except ChildProcessError:
                return
            time.sleep(0.05)


def _screen_text(raw: bytes) -> str:
    """Render raw terminal output into plain lines (the CLI draws with cursor moves)."""
    try:
        import pyte

        screen = pyte.Screen(COLS, ROWS)
        stream = pyte.ByteStream(screen)
        stream.feed(raw)
        lines = [line.rstrip() for line in screen.display]
        return "\n".join(lines).strip("\n")
    except Exception:
        txt = re.sub(rb"\x1b\[[0-9;?<>=]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Z0-9]|\r", b"", raw)
        return txt.decode(errors="replace")


def _plain(raw: bytes) -> str:
    """Escape-stripped text with spacing kept where the CLI moves the cursor right."""
    raw = re.sub(rb"\x1b\[(\d*)C", lambda m: b" " * int(m.group(1) or 1), raw)
    raw = re.sub(rb"\x1b\[[0-9;?<>=]*[A-Za-z]|\x1b\][^\x07]*(\x07|\x1b\\)|\x1b[()][A-Z0-9]|\r", b"", raw)
    return raw.decode(errors="replace")


def _after_created(text: str) -> str:
    """The text after the CLI's "Created cloud session:" line ("" if it hasn't printed it)."""
    m = re.search(r"Created\s*cloud\s*session", text)
    return text[m.start():] if m else ""


def _create_blocking(description: str, cwd: str, trust: bool, timeout: float, cancelled: Callable[[], bool]) -> CloudSession:
    exe = claude_bin()
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            os.chdir(cwd)
            env = dict(os.environ, TERM="xterm-256color", COLUMNS=str(COLS), LINES=str(ROWS))
            env.pop("CLAUDECODE", None)
            os.execvpe(exe, [exe, "--cloud", description], env)
        finally:
            os._exit(127)

    import fcntl
    import termios

    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
    raw = b""
    start = last_out = time.monotonic()
    answered_trust = False
    exited = False
    seen_id_at: float | None = None
    try:
        while True:
            now = time.monotonic()
            if cancelled():
                raise CloudError("cancelled")
            if now - start > timeout:
                break
            r, _, _ = select.select([fd], [], [], 0.25)
            if r:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    chunk = b""
                if not chunk:
                    exited = True
                    break
                raw += chunk
                last_out = now
                if b"\x1b[6n" in chunk:  # answer cursor-position queries so the CLI doesn't stall
                    os.write(fd, b"\x1b[1;1R")
            text = _plain(raw)
            if not answered_trust and any(m in _squash(text) for m in TRUST_MARKERS):
                if not trust:
                    raise NeedsTrust(cwd)
                time.sleep(0.4)
                os.write(fd, b"\x1b[B")  # move to "Yes, I trust this folder"
                time.sleep(0.2)
                os.write(fd, b"\r")
                answered_trust = True
            if seen_id_at is None and "Createdcloudsession" in _squash(text) and SESSION_RE.search(_after_created(text)):
                seen_id_at = now
            if seen_id_at is not None and now - seen_id_at > 2.5:
                break  # printed what we need; it normally exits on its own
            if os.waitpid(pid, os.WNOHANG)[0]:
                exited = True
                # drain what's left
                while select.select([fd], [], [], 0.1)[0]:
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    raw += chunk
                break
            if seen_id_at is None and now - last_out > 25:
                break  # waiting on input we don't know how to answer
    finally:
        _reap(pid)
        try:
            os.close(fd)
        except OSError:
            pass

    text = _plain(raw)
    after = _after_created(text)
    sid = parse_ref(after)
    if not sid:
        errors = [ln.strip() for ln in text.splitlines() if ln.strip().lower().startswith("error")]
        if errors:
            raise CloudError("\n".join(dict.fromkeys(errors)))
        screen = _screen_text(raw)
        tail = "\n".join([ln for ln in screen.splitlines() if ln.strip()][-14:])
        raise CloudError("Claude Code didn't start a cloud session. It showed:\n\n" + (tail or "(nothing)"))

    title = ""
    m = re.search(r"Created\s*cloud\s*session:\s*(.+)", text)
    if m:
        title = m.group(1).strip()
    url = ""
    m = URL_RE.search(after)
    if m:
        url = m.group(0).split("?", 1)[0]
    notes = []
    for ln in after.splitlines():
        s = ln.strip()
        if not s or s.startswith(("Created", "View:", "Resume with:")) or SESSION_RE.fullmatch(s) or s.isdigit():
            continue
        if len(s) > 20:
            notes.append(s)
    return CloudSession(id=sid, title=title or description[:60], url=url, cwd=cwd, note=" ".join(notes[:2]))


async def create_session(description: str, cwd: str, trust: bool = False, timeout: float = 180) -> CloudSession:
    """Start a cloud session for `description`, using the git repo in `cwd` as its source."""
    cancel = {"flag": False}
    try:
        return await asyncio.to_thread(_create_blocking, description, cwd, trust, timeout, lambda: cancel["flag"])
    except asyncio.CancelledError:
        cancel["flag"] = True
        raise


# ---------------------------------------------------------------------------
# Sending a follow-up: `claude -p --cloud <id> --output-format json`
# ---------------------------------------------------------------------------


async def send_message(session_id: str, text: str, cwd: str, timeout: float = 120) -> str:
    """Deliver `text` to the cloud session. Returns its URL. Raises CloudError."""
    exe = claude_bin()
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)
    proc = await asyncio.create_subprocess_exec(
        exe, "-p", "--cloud", session_id, "--output-format", "json",
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(text.encode()), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise CloudError("Timed out sending to the cloud session.")
    stdout = out.decode(errors="replace").strip()
    stderr = err.decode(errors="replace").strip()
    data: dict[str, Any] = {}
    for line in reversed(stdout.splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    if proc.returncode == 0 and data.get("ok"):
        return (data.get("url") or session_url(session_id)).split("?", 1)[0]
    msg = data.get("error") or "\n".join(
        ln for ln in (stderr + "\n" + stdout).splitlines() if ln.strip() and not ln.startswith("Warning: this sign-in")
    )
    raise CloudError(msg.strip() or f"claude exited with code {proc.returncode}")
