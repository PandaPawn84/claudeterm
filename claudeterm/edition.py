"""Which edition of claudeterm this is.

  stable         everything except cloud sessions (the cloud modules aren't shipped)
  cloud-preview  stable + Claude Code cloud sessions, a work in progress

Release builds set EDITION (see scripts/make-release.sh). A source checkout is the cloud preview.
"""

from __future__ import annotations

import importlib.util

EDITION = "cloud-preview"

LABELS = {"stable": "Stable", "cloud-preview": "Cloud Preview"}

# Cloud features need both the edition and the modules (a stable build doesn't include them).
CLOUD = EDITION == "cloud-preview" and importlib.util.find_spec("claudeterm.cloud_app") is not None


def label() -> str:
    return LABELS.get(EDITION, EDITION)
