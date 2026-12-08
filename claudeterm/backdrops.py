"""Animated backdrops drawn behind the chat.

Each effect keeps a little particle state and produces a sparse frame: a dict of
(x, y) -> (glyph, color). The chat log renders that frame in the gaps between
message bubbles, so the backdrop peeks through without hurting readability.
"""

from __future__ import annotations

import math
import random
from typing import Callable

from rich.style import Style
from rich.text import Text
from textual.color import Color

Frame = dict[tuple[int, int], tuple[str, str]]


class Palette:
    """Theme colors pre-blended toward the background at a few brightness levels."""

    LEVELS = 6

    def __init__(self, background: str, colors: list[str], strength: float = 0.75) -> None:
        bg = Color.parse(background)
        self.background = background
        self.shades: list[list[str]] = []
        for c in colors:
            col = Color.parse(c)
            row = []
            for i in range(self.LEVELS):
                amount = (0.15 + 0.85 * (i / (self.LEVELS - 1))) * strength
                row.append(bg.blend(col, amount).hex)
            self.shades.append(row)

    def get(self, index: int, level: float) -> str:
        row = self.shades[index % len(self.shades)]
        i = max(0, min(self.LEVELS - 1, int(level * (self.LEVELS - 1) + 0.5)))
        return row[i]


class Effect:
    name = "none"
    label = "None"

    def __init__(self) -> None:
        self.w = self.h = 0
        self.t = 0.0
        self.rng = random.Random(7)

    def resize(self, w: int, h: int) -> None:
        if (w, h) != (self.w, self.h):
            self.w, self.h = w, h
            self.reset()

    def reset(self) -> None:  # pragma: no cover - overridden
        pass

    def step(self, dt: float, pal: Palette) -> Frame:
        self.t += dt
        if self.w <= 0 or self.h <= 0:
            return {}
        return self.draw(dt, pal)

    def draw(self, dt: float, pal: Palette) -> Frame:
        return {}


class Constellation(Effect):
    name, label = "constellation", "Constellation"
    GLYPHS = "·∙•✦✧*"

    def reset(self) -> None:
        n = max(8, self.w * self.h // 70)
        self.stars = [
            (
                self.rng.randrange(self.w),
                self.rng.randrange(self.h),
                self.rng.random() * math.tau,
                0.3 + self.rng.random() * 1.2,
                self.rng.randrange(4),
            )
            for _ in range(n)
        ]
        self.comet: list[float] | None = None

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        for x, y, ph, speed, ci in self.stars:
            v = 0.5 + 0.5 * math.sin(self.t * speed + ph)
            g = self.GLYPHS[min(len(self.GLYPHS) - 1, int(v * 3.2))] if v > 0.15 else "·"
            f[(x, y)] = (g, pal.get(ci, v * 0.8))
        if self.comet is None and self.rng.random() < dt * 0.12:
            self.comet = [self.rng.randrange(self.w // 2 + 1), 0.0, 0.0]
        if self.comet:
            cx, cy, age = self.comet
            for k in range(6):
                x, y = int(cx - k * 2), int(cy - k)
                if 0 <= x < self.w and 0 <= y < self.h:
                    f[(x, y)] = ("━" if k else "✦", pal.get(2, 1 - k / 6))
            self.comet = [cx + dt * 30, cy + dt * 15, age + dt]
            if cx > self.w + 12 or cy > self.h + 6:
                self.comet = None
        return f


class Starfield(Effect):
    name, label = "starfield", "Warp starfield"

    def reset(self) -> None:
        self.stars = [self._new() for _ in range(max(10, self.w * self.h // 45))]

    def _new(self) -> list[float]:
        return [self.rng.uniform(-1, 1), self.rng.uniform(-1, 1), self.rng.uniform(0.1, 1.0)]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        cx, cy = self.w / 2, self.h / 2
        for s in self.stars:
            s[2] -= dt * 0.25
            if s[2] <= 0.02:
                s[:] = self._new()
                s[2] = 1.0
            x = int(cx + s[0] / s[2] * cx * 0.5)
            y = int(cy + s[1] / s[2] * cy * 0.5)
            if 0 <= x < self.w and 0 <= y < self.h:
                b = 1 - s[2]
                g = "·" if b < 0.4 else ("•" if b < 0.75 else "✦")
                f[(x, y)] = (g, pal.get(3, b))
            else:
                s[:] = self._new()
        return f


class Rain(Effect):
    name, label = "rain", "Glyph rain"
    GLYPHS = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄ0123456789<>/\\{}[]=+*"

    def reset(self) -> None:
        self.drops = [self._new(x) for x in range(0, self.w, 2)]

    def _new(self, x: int) -> list[float]:
        return [x, -self.rng.uniform(0, self.h * 2), self.rng.uniform(6, 18), self.rng.randint(4, 14)]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        for d in self.drops:
            d[1] += d[2] * dt
            head = int(d[1])
            length = int(d[3])
            for k in range(length):
                y = head - k
                if 0 <= y < self.h:
                    g = self.GLYPHS[(y * 7 + int(d[0]) * 13 + int(self.t * 3) * (k % 3 == 0)) % len(self.GLYPHS)]
                    lvl = 1.0 if k == 0 else 0.75 * (1 - k / length)
                    f[(int(d[0]), y)] = (g, pal.get(2 if k == 0 else 0, lvl))
            if head - length > self.h:
                d[:] = self._new(int(d[0]))
        return f


class AuroraFx(Effect):
    name, label = "aurora", "Aurora"
    GLYPHS = "╎│┃"

    def reset(self) -> None:
        self.dots = [(self.rng.randrange(self.w), self.rng.randrange(self.h)) for _ in range(self.w * self.h // 120)]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        t = self.t
        top = self.h
        for x in range(self.w):
            wave = math.sin(x * 0.07 + t * 0.6) + 0.6 * math.sin(x * 0.023 - t * 0.35) + 0.3 * math.sin(x * 0.17 + t * 1.3)
            base = int(top * 0.08 + (wave + 1.9) * top * 0.1)
            length = int(top * (0.45 + 0.2 * math.sin(x * 0.05 + t * 0.4)))
            inten = 0.5 + 0.5 * math.sin(x * 0.11 - t * 0.8)
            if inten < 0.25:
                continue
            ci = 0 if math.sin(x * 0.03 + t * 0.2) > 0 else 1
            for k in range(max(1, length)):
                y = base + k
                if 0 <= y < self.h:
                    fade = 1 - k / max(1, length)
                    lvl = inten * fade
                    if lvl < 0.12:
                        continue
                    g = self.GLYPHS[min(2, int(lvl * 3))]
                    f[(x, y)] = (g, pal.get(ci if k < length * 0.6 else 2, lvl))
        for x, y in self.dots:
            if (x, y) not in f:
                f[(x, y)] = ("·", pal.get(3, 0.3 + 0.3 * math.sin(t + x)))
        return f


class SynthGrid(Effect):
    name, label = "synthgrid", "Synth horizon"

    def reset(self) -> None:
        self.stars = [(self.rng.randrange(self.w), self.rng.randrange(max(1, self.h // 2))) for _ in range(self.w * self.h // 90)]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        w, h = self.w, self.h
        horizon = int(h * 0.58)
        cx = w / 2
        for x, y in self.stars:
            if y < horizon - 1:
                f[(x, y)] = ("·", pal.get(1, 0.4 + 0.3 * math.sin(self.t * 2 + x)))
        # Sun: a striped half-disc sitting on the horizon.
        r = max(3, min(h * 0.32, w * 0.12))
        for y in range(max(0, int(horizon - r)), horizon):
            dy = horizon - y
            if dy % 3 == 0 and dy < r * 0.6:
                continue
            half = math.sqrt(max(0.0, r * r - dy * dy)) * 2.1
            for x in range(int(cx - half), int(cx + half) + 1):
                if 0 <= x < w:
                    f[(x, y)] = ("█", pal.get(2 if dy > r * 0.5 else 0, 0.55))
        # Horizon line.
        for x in range(w):
            f[(x, horizon)] = ("━", pal.get(0, 0.9))
        # Floor: receding horizontal lines and converging verticals.
        depth = h - horizon - 1
        if depth > 0:
            phase = (self.t * 0.6) % 1.0
            for i in range(12):
                z = (i + 1 - phase) / 12
                y = horizon + 1 + int(depth * z * z)
                if horizon < y < h:
                    for x in range(w):
                        f[(x, y)] = ("─", pal.get(0, 0.35 + 0.5 * z))
            for k in range(-14, 15):
                for y in range(horizon + 1, h):
                    p = (y - horizon) / depth
                    x = int(cx + k * p * w / 14)
                    if 0 <= x < w:
                        f[(x, y)] = ("╱" if k < 0 else ("╲" if k > 0 else "│"), pal.get(1, 0.3 + 0.5 * p))
        return f


class Particles(Effect):
    """Generic drifting particles: snow, petals, bubbles, embers, dust."""

    glyphs = "·"
    count_div = 60
    vy = (2.0, 5.0)  # rows per second, positive = down
    vx = (-0.5, 0.5)
    sway = 0.6
    colors = (3,)
    flicker = False

    def reset(self) -> None:
        self.ps = [self._new(initial=True) for _ in range(max(6, self.w * self.h // self.count_div))]

    def _new(self, initial: bool = False) -> list[float]:
        down = self.vy[0] > 0
        y = self.rng.uniform(0, self.h) if initial else (-1.0 if down else self.h + 1.0)
        return [
            self.rng.uniform(0, self.w),
            y,
            self.rng.uniform(*self.vx),
            self.rng.uniform(*self.vy),
            self.rng.random() * math.tau,
            self.rng.randrange(len(self.glyphs)),
            self.rng.choice(self.colors),
        ]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        for p in self.ps:
            p[0] += (p[2] + self.sway * math.sin(self.t * 1.3 + p[4])) * dt * 2
            p[1] += p[3] * dt
            if not (-2 <= p[1] <= self.h + 2) or not (-4 <= p[0] <= self.w + 4):
                p[:] = self._new()
                continue
            x, y = int(p[0]), int(p[1])
            if 0 <= x < self.w and 0 <= y < self.h:
                lvl = 0.75
                if self.flicker:
                    lvl = 0.35 + 0.65 * abs(math.sin(self.t * 3 + p[4]))
                f[(x, y)] = (self.glyphs[int(p[5])], pal.get(int(p[6]), lvl))
        return f


class Snow(Particles):
    name, label = "snow", "Snowfall"
    glyphs = "··∗*•"
    count_div = 40
    vy = (1.5, 4.0)
    colors = (3, 0)


class Petals(Particles):
    name, label = "petals", "Cherry petals"
    glyphs = "✿❀·°∙"
    count_div = 70
    vy = (1.2, 3.0)
    vx = (0.3, 1.2)
    sway = 1.0
    colors = (0, 2, 1)


class Bubbles(Particles):
    name, label = "bubbles", "Bubbles"
    glyphs = "°oO·∘"
    count_div = 65
    vy = (-4.0, -1.5)
    vx = (-0.2, 0.2)
    sway = 0.8
    colors = (0, 2)


class Embers(Particles):
    name, label = "embers", "Embers"
    glyphs = "·˙•*."
    count_div = 55
    vy = (-6.0, -2.0)
    vx = (-0.4, 0.6)
    sway = 0.7
    colors = (0, 1, 2)
    flicker = True


class Dust(Particles):
    name, label = "dust", "Floating dust"
    glyphs = "··∙"
    count_div = 90
    vy = (-0.6, 0.6)
    vx = (-0.6, 0.6)
    sway = 0.4
    colors = (0, 1)


class Fireflies(Effect):
    name, label = "fireflies", "Fireflies"

    def reset(self) -> None:
        self.flies = [
            [self.rng.uniform(0, self.w), self.rng.uniform(self.h * 0.2, self.h), self.rng.random() * math.tau, self.rng.uniform(0.4, 1.2)]
            for _ in range(max(6, self.w * self.h // 110))
        ]
        self.grass = [self.rng.choice("ʷ╷╵ ") for _ in range(self.w)]

    def draw(self, dt: float, pal: Palette) -> Frame:
        f: Frame = {}
        for fl in self.flies:
            fl[2] += dt * fl[3]
            fl[0] = (fl[0] + math.cos(fl[2] * 1.7) * dt * 2) % max(1, self.w)
            fl[1] = min(self.h - 1, max(0, fl[1] + math.sin(fl[2] * 1.3) * dt * 1.2))
            glow = max(0.0, math.sin(self.t * fl[3] * 2 + fl[2] * 3))
            if glow > 0.2:
                f[(int(fl[0]), int(fl[1]))] = ("•" if glow > 0.6 else "·", pal.get(0, glow))
        for x, g in enumerate(self.grass):
            if g != " ":
                f[(x, self.h - 1)] = (g, pal.get(1, 0.4))
        return f


class NoFx(Effect):
    name, label = "none", "None"


EFFECTS: dict[str, Callable[[], Effect]] = {
    cls.name: cls
    for cls in [Constellation, Starfield, Rain, AuroraFx, SynthGrid, Snow, Petals, Bubbles, Embers, Fireflies, Dust, NoFx]
}


def render_frame(frame: Frame, w: int, h: int) -> Text:
    """Turn a sparse frame into a Text block of exactly h lines of w cells."""
    rows: dict[int, list[tuple[int, str, str]]] = {}
    for (x, y), (g, color) in frame.items():
        if 0 <= x < w and 0 <= y < h:
            rows.setdefault(y, []).append((x, g, color))
    text = Text(no_wrap=True, overflow="crop", end="")
    styles: dict[str, Style] = {}
    for y in range(h):
        items = rows.get(y)
        if not items:
            text.append(" " * w)
        else:
            items.sort()
            cursor = 0
            for x, g, color in items:
                if x < cursor:
                    continue
                if x > cursor:
                    text.append(" " * (x - cursor))
                st = styles.get(color)
                if st is None:
                    st = styles[color] = Style(color=color)
                text.append(g, st)
                cursor = x + 1
            if cursor < w:
                text.append(" " * (w - cursor))
        if y < h - 1:
            text.append("\n")
    return text
