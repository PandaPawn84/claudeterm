"""An embedded terminal pane: a real login shell on a PTY, emulated with pyte."""

from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import shlex
import signal
import subprocess
import sys
import struct
import termios

import pyte
from rich.style import Style
from rich.text import Text
from textual import events
from textual.widget import Widget

# pyte color names -> rich color names
_COLORS = {
    "black": "black", "red": "red", "green": "green", "brown": "yellow", "yellow": "yellow",
    "blue": "blue", "magenta": "magenta", "cyan": "cyan", "white": "white",
    "brightblack": "bright_black", "brightred": "bright_red", "brightgreen": "bright_green",
    "brightbrown": "bright_yellow", "brightyellow": "bright_yellow", "brightblue": "bright_blue",
    "brightmagenta": "bright_magenta", "brightcyan": "bright_cyan", "brightwhite": "bright_white",
}

_KEYS = {
    "enter": "\r", "tab": "\t", "backspace": "\x7f", "escape": "\x1b", "delete": "\x1b[3~",
    "up": "\x1b[A", "down": "\x1b[B", "right": "\x1b[C", "left": "\x1b[D",
    "home": "\x1b[H", "end": "\x1b[F", "pageup": "\x1b[5~", "pagedown": "\x1b[6~",
    "shift+tab": "\x1b[Z", "insert": "\x1b[2~",
}


def _color(c: str) -> str | None:
    if c == "default":
        return None
    if c in _COLORS:
        return _COLORS[c]
    if len(c) == 6:
        try:
            int(c, 16)
            return "#" + c
        except ValueError:
            return None
    return None


class ShellPane(Widget, can_focus=True):
    DEFAULT_CSS = """
    ShellPane { height: 1fr; background: $background; padding: 0 1; }
    """

    def __init__(self, cwd: str, **kw) -> None:
        super().__init__(**kw)
        self.cwd = cwd
        self.screen_ = pyte.Screen(80, 24)
        self.stream = pyte.ByteStream(self.screen_)
        self.fd: int | None = None
        self.pid: int | None = None
        self._styles: dict[tuple, Style] = {}

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self.pid is not None:
            return
        shell = os.environ.get("SHELL", "/bin/zsh" if os.path.exists("/bin/zsh") else "/bin/bash")
        pid, fd = pty.fork()
        if pid == 0:  # child
            try:
                os.chdir(self.cwd)
            except OSError:
                pass
            env = dict(os.environ, TERM="xterm-256color", CLAUDETERM="1", COLORTERM="truecolor")
            os.execvpe(shell, [shell, "-l"], env)
        self.pid, self.fd = pid, fd
        self._resize_pty()
        asyncio.get_running_loop().add_reader(fd, self._on_output)

    def on_unmount(self) -> None:
        self.stop()

    def stop(self) -> None:
        if self.fd is not None:
            try:
                asyncio.get_running_loop().remove_reader(self.fd)
            except Exception:
                pass
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        if self.pid is not None:
            try:
                os.kill(self.pid, signal.SIGHUP)
                os.waitpid(self.pid, os.WNOHANG)
            except OSError:
                pass
            self.pid = None

    def _on_output(self) -> None:
        assert self.fd is not None
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            data = b""
        if not data:
            self.stop()
            self.screen_.draw("\r\n[process exited, press any key for a new shell]")
            self.refresh()
            return
        self.stream.feed(data)
        self.refresh()

    # -- working directory ---------------------------------------------------
    def current_dir(self) -> str | None:
        """The shell's live working directory (None if not running/unknown)."""
        if self.pid is None:
            return None
        try:
            if sys.platform.startswith("linux"):
                return os.readlink(f"/proc/{self.pid}/cwd")
            out = subprocess.run(
                ["lsof", "-a", "-p", str(self.pid), "-d", "cwd", "-Fn"],
                capture_output=True, text=True, timeout=2,
            ).stdout
            for line in out.splitlines():
                if line.startswith("n"):
                    return line[1:]
        except Exception:
            return None
        return None

    def is_idle(self) -> bool:
        """True when the shell itself is in the foreground (no command running)."""
        if self.fd is None or self.pid is None:
            return False
        try:
            return os.tcgetpgrp(self.fd) == self.pid
        except OSError:
            return False

    def cd(self, path: str) -> bool:
        """Move the shell to `path` if it's sitting at a prompt. Returns True if sent."""
        if self.pid is None:
            self.cwd = path  # takes effect when the shell starts
            return True
        if not self.is_idle():
            return False
        # Leading space keeps it out of history for most shells; ^U clears a half-typed line.
        os.write(self.fd, ("\x15 cd -- " + shlex.quote(path) + "\r").encode())
        return True

    # -- size --------------------------------------------------------------
    def on_resize(self, event: events.Resize) -> None:
        w, h = max(10, self.content_size.width), max(3, self.content_size.height)
        self.screen_.resize(h, w)
        self._resize_pty()

    def _resize_pty(self) -> None:
        if self.fd is None:
            return
        rows, cols = self.screen_.lines, self.screen_.columns
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    # -- input -------------------------------------------------------------
    def write(self, data: str) -> None:
        if self.fd is None:
            self.start()
            return
        os.write(self.fd, data.encode())

    def on_key(self, event: events.Key) -> None:
        # Leave app-level shortcuts alone.
        if event.key in ("ctrl+t", "ctrl+q", "f2", "f3"):
            return
        data = _KEYS.get(event.key)
        if data is None and event.key.startswith("ctrl+") and len(event.key) == 6:
            data = chr(ord(event.key[-1]) & 0x1F)
        if data is None and event.character:
            data = event.character
        if data:
            event.stop()
            event.prevent_default()
            self.write(data)

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        self.write(event.text)

    def on_focus(self) -> None:
        self.start()

    # -- render ------------------------------------------------------------
    def render(self) -> Text:
        scr = self.screen_
        text = Text(no_wrap=True, overflow="crop", end="")
        cursor = (scr.cursor.y, scr.cursor.x) if self.has_focus and not scr.cursor.hidden else None
        for y in range(scr.lines):
            row = scr.buffer[y]
            run_style = None
            run = []
            for x in range(scr.columns):
                ch = row[x]
                key = (ch.fg, ch.bg, ch.bold, ch.italics, ch.underscore, ch.reverse, cursor == (y, x))
                st = self._styles.get(key)
                if st is None:
                    st = self._styles[key] = Style(
                        color=_color(ch.fg),
                        bgcolor=_color(ch.bg),
                        bold=ch.bold,
                        italic=ch.italics,
                        underline=ch.underscore,
                        reverse=ch.reverse ^ (cursor == (y, x)),
                    )
                if st is not run_style and run:
                    text.append("".join(run), run_style)
                    run = []
                run_style = st
                run.append(ch.data)  # "" for the 2nd cell of a wide glyph
            if run:
                text.append("".join(run), run_style)
            if y < scr.lines - 1:
                text.append("\n")
        return text
