"""Tiny JSON-backed settings store at ~/.config/claudeterm/config.json."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "claudeterm"
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULTS: dict[str, Any] = {
    "theme": "claude",
    "backdrop": "auto",  # "auto" = the theme's own backdrop
    "backdrop_fps": 8,
    "model": None,  # None = Claude Code's default
    "permission_mode": "auto",
    "show_thinking": True,
    "sidebar": True,
    "buddy": True,
}


class Config(dict):
    def __init__(self) -> None:
        super().__init__(DEFAULTS)
        try:
            self.update(json.loads(CONFIG_PATH.read_text()))
        except (OSError, ValueError):
            pass
        self._migrate()

    def _migrate(self) -> None:
        # Before version 2, saving wrote every default, so "default" (ask before acting) is in
        # everyone's file whether they picked it or not. Move those to the new default, auto.
        if self.get("config_version", 1) < 2:
            if self.get("permission_mode") == "default":
                self["permission_mode"] = "auto"
            self["config_version"] = 2
            self.save()

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(self, indent=2))
        except OSError:
            pass
