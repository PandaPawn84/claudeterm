"""The little pixel Claude buddy, drawn with half-block characters.

Each terminal cell holds two vertical pixels (▀ / ▄ / █), which makes square
pixels in most fonts. Poses are built from one base sprite plus small tweaks.
"""

from __future__ import annotations

import math
import random
import time

from rich.style import Style
from rich.text import Text
from textual.reactive import reactive
from textual.widget import Widget

BODY = "#D97757"
EYE = "#141413"

# 12 x 8 pixels. X = body, E = eye, . = empty
BASE = [
    "..XXXXXXXX..",
    "..XEXXXXEX..",
    "XXXXXXXXXXXX",
    "XXXXXXXXXXXX",
    "..XXXXXXXX..",
    "..XXXXXXXX..",
    "..X.X..X.X..",
    "..X.X..X.X..",
]


def _set(grid: list[list[str]], r: int, c: int, v: str) -> None:
    if 0 <= r < len(grid) and 0 <= c < len(grid[0]):
        grid[r][c] = v


def pose(name: str = "idle", step: int = 0, blink: bool = False) -> list[str]:
    g = [list(row) for row in BASE]
    if blink:
        for r, row in enumerate(g):
            for c, v in enumerate(row):
                if v == "E":
                    g[r][c] = "X"
        _set(g, 1, 3, "e")
        _set(g, 1, 8, "e")
    if name == "walk":
        # Legs scissor: alternate pairs lift.
        if step % 2:
            for c in (2, 7):
                _set(g, 7, c, ".")
        else:
            for c in (4, 9):
                _set(g, 7, c, ".")
    elif name == "wave":
        # Right arm raised, waving up and down.
        for r in (2, 3):
            _set(g, r, 10, ".")
            _set(g, r, 11, ".")
        up = step % 2 == 0
        for r in ((0, 1) if up else (1, 2)):
            _set(g, r, 10, "X")
            _set(g, r, 11, "X")
    elif name == "cheer":
        for r in (2, 3):
            for c in (0, 1, 10, 11):
                _set(g, r, c, ".")
        for r in (0, 1):
            for c in (0, 1, 10, 11):
                _set(g, r, c, "X")
    elif name == "sad":
        for c in (0, 11):
            _set(g, 2, c, ".")
            _set(g, 4, c, "X")
        _set(g, 1, 3, "X")
        _set(g, 1, 8, "X")
        _set(g, 2, 3, "E")
        _set(g, 2, 8, "E")
    elif name == "think":
        # Looks up and to the side.
        _set(g, 1, 3, "X")
        _set(g, 1, 8, "X")
        _set(g, 0, 4, "E")
        _set(g, 0, 9, "E")
    return ["".join(row) for row in g]


_STYLES: dict[tuple[str | None, str | None], Style] = {}


def _style(fg: str | None, bg: str | None) -> Style:
    key = (fg, bg)
    if key not in _STYLES:
        _STYLES[key] = Style(color=fg, bgcolor=bg)
    return _STYLES[key]


def _color(ch: str) -> str | None:
    if ch == "X":
        return BODY
    if ch in ("E", "e"):
        return EYE if ch == "E" else BODY
    return None


def render_sprite(rows: list[str], scale: int = 1, lift: int = 0, x: int = 0, width: int | None = None, lines: int | None = None) -> list[Text]:
    """Render pixel rows to Text lines. `lift` raises the sprite by N pixels."""
    pix = [[c for c in row for _ in range(scale)] for row in rows for _ in range(scale)]
    w = len(pix[0])
    total_px = (lines * 2) if lines else len(pix) + (len(pix) % 2)
    canvas: list[list[str]] = [["."] * w for _ in range(total_px)]
    top = total_px - len(pix) - lift
    for r, row in enumerate(pix):
        rr = top + r
        if 0 <= rr < total_px:
            canvas[rr] = row
    out: list[Text] = []
    width = width if width is not None else x + w
    for r in range(0, total_px, 2):
        t = Text(" " * x, no_wrap=True, overflow="crop", end="")
        upper, lower = canvas[r], canvas[r + 1]
        for c in range(w):
            a, b = _color(upper[c]), _color(lower[c])
            if a and b:
                t.append("▀", _style(a, b)) if a != b else t.append("█", _style(a, None))
            elif a:
                t.append("▀", _style(a, None))
            elif b:
                t.append("▄", _style(b, None))
            else:
                t.append(" ")
        pad = width - x - w
        if pad > 0:
            t.append(" " * pad)
        out.append(t)
    return out


class Mascot(Widget):
    """A standalone, idly bobbing and blinking buddy (used on the welcome screen)."""

    DEFAULT_CSS = "Mascot { width: auto; height: auto; }"

    def __init__(self, scale: int = 2, **kw) -> None:
        super().__init__(**kw)
        self.scale = scale
        self._t0 = time.monotonic()
        self._blink_until = 0.0
        self._wave_until = time.monotonic() + 2.0

    def on_mount(self) -> None:
        self.set_interval(0.25, self.refresh)

    def get_content_width(self, container, viewport) -> int:
        return 12 * self.scale

    def get_content_height(self, container, viewport, width) -> int:
        return (8 * self.scale) // 2 + 1

    def render(self) -> Text:
        now = time.monotonic()
        step = int((now - self._t0) * 4)
        if now > self._blink_until and random.random() < 0.04:
            self._blink_until = now + 0.25
        name = "wave" if now < self._wave_until else "idle"
        if random.random() < 0.004:
            self._wave_until = now + 2.0
        lift = 1 if (step // 2) % 2 else 0
        lines = render_sprite(pose(name, step, blink=now < self._blink_until), self.scale, lift=lift, lines=(8 * self.scale) // 2 + 1)
        return Text("\n").join(lines)


class BuddyBar(Widget):
    """The buddy's lane above the input. It walks while Claude works, waves when it
    needs you, cheers when a task finishes, and naps when idle."""

    DEFAULT_CSS = """
    BuddyBar { height: 5; margin: 0 2; }
    BuddyBar.hidden { display: none; }
    """

    mood: reactive[str] = reactive("idle")
    status: reactive[str] = reactive("")

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.x = 0.0
        self.dir = 1
        self.step = 0
        self._blink_until = 0.0
        self._mood_until = 0.0
        self._after = "idle"
        self._last = time.monotonic()

    def on_mount(self) -> None:
        self.set_interval(0.12, self._tick)

    def set_mood(self, mood: str, seconds: float = 0.0, then: str = "idle") -> None:
        self.mood = mood
        self._mood_until = time.monotonic() + seconds if seconds else 0.0
        self._after = then

    def _tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last
        self._last = now
        self.step += 1
        if self._mood_until and now > self._mood_until:
            self._mood_until = 0.0
            self.mood = self._after
        if now > self._blink_until and random.random() < 0.03:
            self._blink_until = now + 0.2
        if self.mood == "walk":
            lane = max(0, min(self.size.width - 12, 28))
            self.x += self.dir * dt * 6
            if self.x >= lane:
                self.x, self.dir = lane, -1
            elif self.x <= 0:
                self.x, self.dir = 0, 1
        self.refresh()

    def render(self) -> Text:
        w = self.size.width
        mood = self.mood
        sprite_pose = {"walk": "walk", "wave": "wave", "cheer": "cheer", "sad": "sad", "think": "think"}.get(mood, "idle")
        step = self.step // 2
        lift = 0
        if mood == "walk":
            lift = step % 2
        elif mood == "cheer":
            lift = int(abs(math.sin(self.step * 0.5)) * 3)
        elif mood == "idle":
            lift = 1 if (self.step // 10) % 2 else 0
        x = int(self.x) if mood == "walk" else int(self.x)
        lines = render_sprite(pose(sprite_pose, step, blink=time.monotonic() < self._blink_until), 1, lift=lift, x=x, width=x + 12, lines=5)
        # Speech/status text to the right of the lane.
        text_col = max(x + 14, 44) if mood == "walk" else x + 14
        msg = self.status
        bubble_row = 2
        for i, line in enumerate(lines):
            gap = text_col - line.cell_len
            if i == bubble_row and msg:
                line.append(" " * max(1, gap))
                line.append_text(Text.from_markup(msg) if "[" in msg else Text(msg))
            line.truncate(w)
        if mood == "idle" and not msg:
            lines[bubble_row].append(" " * max(1, text_col - lines[bubble_row].cell_len))
            lines[bubble_row].append("z", style="dim")
            if (self.step // 8) % 2:
                lines[1].append(" " * max(1, text_col + 1 - lines[1].cell_len))
                lines[1].append("z", style="dim")
        return Text("\n").join(lines)
