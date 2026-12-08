"""Color themes. Each theme also names the animated backdrop it looks best with."""

from __future__ import annotations

from dataclasses import dataclass

from textual.theme import Theme


@dataclass(frozen=True)
class ThemeSpec:
    theme: Theme
    backdrop: str
    blurb: str


def _t(name: str, **kw) -> Theme:
    return Theme(name=name, **kw)


THEMES: dict[str, ThemeSpec] = {
    spec.theme.name: spec
    for spec in [
        ThemeSpec(
            _t(
                "claude",
                primary="#D97757",
                secondary="#C2A68C",
                accent="#E8B18F",
                foreground="#F0EEE6",
                background="#1F1E1D",
                surface="#2A2826",
                panel="#353230",
                success="#8DB580",
                warning="#E5B567",
                error="#E06C5F",
                dark=True,
            ),
            "constellation",
            "Warm charcoal and Claude coral, with a slow constellation.",
        ),
        ThemeSpec(
            _t(
                "paper",
                primary="#C96442",
                secondary="#8A7D6B",
                accent="#B5562F",
                foreground="#2B2A27",
                background="#F5F4ED",
                surface="#EDEBE2",
                panel="#E3E0D4",
                success="#4F7A42",
                warning="#A36B12",
                error="#B03A2E",
                dark=False,
            ),
            "dust",
            "Light, like the desktop app on a sunny afternoon.",
        ),
        ThemeSpec(
            _t(
                "aurora",
                primary="#7FE0C4",
                secondary="#9C8CFF",
                accent="#C38CFF",
                foreground="#E4ECF7",
                background="#0B1020",
                surface="#131A30",
                panel="#1B2440",
                success="#7FE0A0",
                warning="#F2D27A",
                error="#FF7A90",
                dark=True,
            ),
            "aurora",
            "Northern lights rippling over a polar night.",
        ),
        ThemeSpec(
            _t(
                "synthwave",
                primary="#FF4FD8",
                secondary="#00E5FF",
                accent="#FFB000",
                foreground="#F8E8FF",
                background="#140A24",
                surface="#1F1236",
                panel="#2A1847",
                success="#5CFFB0",
                warning="#FFB000",
                error="#FF4F6D",
                dark=True,
            ),
            "synthgrid",
            "Neon horizon, retro sun, endless grid.",
        ),
        ThemeSpec(
            _t(
                "mainframe",
                primary="#39FF6A",
                secondary="#1FAF4A",
                accent="#B6FFC8",
                foreground="#C8FFD4",
                background="#030805",
                surface="#08140C",
                panel="#0D1F13",
                success="#39FF6A",
                warning="#E8FF5A",
                error="#FF5A5A",
                dark=True,
            ),
            "rain",
            "Green phosphor and falling glyphs.",
        ),
        ThemeSpec(
            _t(
                "sakura",
                primary="#FF9EC4",
                secondary="#C9A0DC",
                accent="#FFD1E3",
                foreground="#FBEFF4",
                background="#1E1419",
                surface="#2A1C23",
                panel="#36242D",
                success="#A8E6A1",
                warning="#FFD59E",
                error="#FF7B8A",
                dark=True,
            ),
            "petals",
            "Cherry blossoms drifting through dusk.",
        ),
        ThemeSpec(
            _t(
                "abyss",
                primary="#4FC3F7",
                secondary="#26A69A",
                accent="#80DEEA",
                foreground="#DDF3FA",
                background="#04121C",
                surface="#0A1E2C",
                panel="#10293B",
                success="#69F0AE",
                warning="#FFD54F",
                error="#FF8A80",
                dark=True,
            ),
            "bubbles",
            "Deep ocean, rising bubbles.",
        ),
        ThemeSpec(
            _t(
                "campfire",
                primary="#FF8C42",
                secondary="#FFC15E",
                accent="#FF5E3A",
                foreground="#FBE9D7",
                background="#160D08",
                surface="#22150D",
                panel="#2E1C12",
                success="#B5D99C",
                warning="#FFC15E",
                error="#FF5E3A",
                dark=True,
            ),
            "embers",
            "Embers floating up from a late-night fire.",
        ),
        ThemeSpec(
            _t(
                "frost",
                primary="#88C0D0",
                secondary="#81A1C1",
                accent="#B48EAD",
                foreground="#ECEFF4",
                background="#1C2028",
                surface="#252A34",
                panel="#2E3440",
                success="#A3BE8C",
                warning="#EBCB8B",
                error="#BF616A",
                dark=True,
            ),
            "snow",
            "Quiet arctic blues and gentle snowfall.",
        ),
        ThemeSpec(
            _t(
                "meadow",
                primary="#E6C84F",
                secondary="#9CCB6B",
                accent="#F2E394",
                foreground="#EEF2DF",
                background="#0F1710",
                surface="#172318",
                panel="#203021",
                success="#9CCB6B",
                warning="#E6C84F",
                error="#E0735A",
                dark=True,
            ),
            "fireflies",
            "Summer night, fireflies over tall grass.",
        ),
    ]
}

DEFAULT_THEME = "claude"
