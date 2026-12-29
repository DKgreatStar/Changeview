"""All settings in one place. Every part of the system has an on/off switch."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def private_folder(folder: Path) -> Path:
    """Make a folder for recordings or the browser's profile that other users of this computer cannot open."""
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":                        # on Windows, folders in the home folder are private already
        for f in (folder, *folder.parents):
            if f.name == ".changeview":
                f.chmod(0o700)
    return folder


@dataclass
class Config:
    # ---- On/off switches -------------------------------------------------
    use_small_picture: bool = True    # off = full pictures are sent at original size
    use_crops: bool = True            # off = every change sends a whole picture
    use_scroll: bool = True           # describe scrolling instead of resending the page
    use_text_reader: bool = True      # read on-screen words at original resolution
    use_patterns: bool = False        # ON TRIAL: repeating motion becomes a text note
    use_compact: bool = False         # ON TRIAL: take empty space out of whole-screen pictures
    use_memory: bool = True           # drop old images, keep notes and a summary
    use_backup: bool = True           # keep the original video plus a searchable index
    use_zoom: bool = True             # let the AI ask for a sharp crop (needs use_backup)

    # ---- Pictures --------------------------------------------------------
    small_width: int = 960
    crop_padding: int = 12
    min_crop_width: int = 224         # small crops get some surroundings; this costs little
    min_crop_height: int = 112
    max_crops_per_step: int = 6
    crop_style: str = "tight"         # only the words or lines that changed; "context" adds surroundings (see exact.py)

    # ---- Change detector -------------------------------------------------
    analysis_fps: float = 8.0         # how often frames are examined
    pixel_threshold: int = 24         # 0-255; fainter differences are ignored
    min_changed_pixels: int = 14      # smaller specks are ignored
    merge_distance: int = 18          # nearby changes are joined into one box
    big_change_fraction: float = 0.45 # more of the screen than this = new picture
    settle_seconds: float = 0.3       # an area must be still this long to count as finished
    max_hold_seconds: float = 2.5     # but never wait longer than this

    # ---- Fresh pictures, so the AI does not lose track -------------------
    refresh_every_changes: int = 10   # 0 = never
    refresh_every_seconds: float = 60 # 0 = never
    closing_picture: bool = True      # finish with a whole picture if anything changed since the last

    # ---- Pattern tracker -------------------------------------------------
    pattern_window_seconds: float = 4.0
    pattern_min_changes: int = 4

    # ---- Backup index ----------------------------------------------------
    index_text_seconds: float = 5.0   # read the whole screen this often
    thumbnail_seconds: float = 5.0

    # ---- Memory ----------------------------------------------------------
    image_token_budget: int = 12000   # older images are dropped beyond this
    max_tool_rounds: int = 6          # how many times the AI may look closer

    # ---- Token counting (Claude's published 28x28 patch rule) ------------
    token_tier: str = "high"          # "high" (Claude 4.7 and later) or "standard"

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
        return cls(**data)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def check(self) -> None:
        for name in ("small_width", "analysis_fps", "min_crop_width", "min_crop_height"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be above zero")
        if self.token_tier not in ("high", "standard"):
            raise ValueError("token_tier must be high or standard")

    def set(self, assignment: str) -> None:
        """Apply a 'name=value' override from the command line."""
        name, sep, raw = assignment.partition("=")
        name = name.strip().replace("-", "_")
        types = {f.name: type(getattr(self, f.name)) for f in fields(self)}
        if not sep or name not in types:
            raise ValueError(f"Unknown setting: {assignment}")
        kind = types[name]
        if kind is bool:
            low = raw.strip().lower()
            if low not in ("on", "off", "true", "false", "1", "0", "yes", "no"):
                raise ValueError(f"{name} must be on or off")
            value = low in ("on", "true", "1", "yes")
        else:
            value = kind(raw)
        setattr(self, name, value)
