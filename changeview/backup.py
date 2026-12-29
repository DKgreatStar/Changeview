"""Backup store: the untouched original plus a searchable index of what is in it.

Some entries come from the change detector. Others (whole-screen text, thumbnails,
speech) are collected at regular times, so they still exist when the detector
missed something.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path

import cv2
import numpy as np

from .frames import list_screenshots, read_image, screenshot_at, write_image


def clock(t: float) -> str:
    minutes, tenths = divmod(round(max(0.0, t) * 10), 600)      # round first, so 59.97 is 1:00.0
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{tenths / 10:04.1f}" if hours else f"{minutes}:{tenths / 10:04.1f}"


def video_frame_at(source: Path, t: float) -> np.ndarray | None:
    """The frame showing at time t.

    Jumping lands in the wrong place in recordings that skip still frames, and does nothing in
    videos without an index. So look where a jump landed, then walk forward to the exact frame.
    """
    limit = t * 1000 + 1                       # milliseconds; times are saved rounded to the nearest one

    def jump(to: float) -> tuple[cv2.VideoCapture, float | None]:
        cap = cv2.VideoCapture(str(source))
        if to > 0:
            cap.set(cv2.CAP_PROP_POS_MSEC, to)
        return cap, cap.get(cv2.CAP_PROP_POS_MSEC) if cap.grab() else None

    def landing(to: float) -> float | None:
        cap, at = jump(to)
        cap.release()
        return at

    start = max(0.0, limit - 1000)
    at = landing(start)
    if start and (at is None or not limit - 10_000 < at <= limit):
        low, high = 0.0, limit                 # find the latest jump that does not go too far
        for _ in range(8):
            middle = (low + high) / 2
            at = landing(middle)
            if at is None or at > limit:
                high = middle
            else:
                low = middle
                if at > limit - 5000:
                    break
        start = low

    cap, at = jump(start)
    steps = 0
    while at is not None and at <= limit:
        steps += 1
        at = cap.get(cv2.CAP_PROP_POS_MSEC) if cap.grab() else None
    cap.release()
    for back in range(min(10, max(1, steps))):       # a damaged frame falls back to the one before it
        cap, _ = jump(start)
        for _ in range(steps - 1 - back):
            cap.grab()
        ok, image = cap.retrieve()
        cap.release()
        if ok:
            return image
    return None


class BackupStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "thumbnails").mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.folder / "index.db")
        self.db.execute("CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY, t REAL, "
                        "kind TEXT, text TEXT, x INT, y INT, w INT, h INT, mark INT)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, content='')")
        self.db.execute("CREATE INDEX IF NOT EXISTS by_time ON entries (t)")

    def close(self) -> None:
        self.db.commit()
        self.db.close()

    def discard(self) -> None:
        """Let go of the files without saving, so an unfinished session can be deleted."""
        self.db.close()

    # ---- saving ----------------------------------------------------------
    def keep_original(self, source: Path) -> None:
        source = Path(source)
        if source.is_dir():
            target = self.folder / "original"
            target.mkdir(exist_ok=True)
            for path in list_screenshots(source):
                shutil.copy2(path, target / path.name)
        else:
            shutil.copy2(source, self.folder / f"original{source.suffix.lower()}")

    def add(self, t: float, kind: str, text: str = "", box=None, mark: int | None = None) -> None:
        x, y, w, h = (int(v) for v in box) if box is not None else (None,) * 4
        row = self.db.execute("INSERT INTO entries (t, kind, text, x, y, w, h, mark) "
                              "VALUES (?,?,?,?,?,?,?,?)", (t, kind, text, x, y, w, h, mark))
        if text:
            self.db.execute("INSERT INTO words (rowid, text) VALUES (?, ?)", (row.lastrowid, text))

    def add_thumbnail(self, t: float, image: np.ndarray) -> None:
        h, w = image.shape[:2]
        small = cv2.resize(image, (320, round(h * 320 / w)), interpolation=cv2.INTER_AREA)
        path = self.folder / "thumbnails" / f"{int(t * 1000):09d}.jpg"
        write_image(path, small)
        self.add(t, "thumbnail")

    def add_transcript(self, path: Path) -> int:
        """Load speech from a .srt or .vtt subtitle file."""
        data = Path(path).read_bytes()
        try:
            text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")      # older Windows subtitle programs
        blocks = re.split(r"\n\s*\n", text.replace("\r", ""))
        stamp = re.compile(r"(?:(\d+):)?(\d+):(\d+)[.,](\d+)\s*-->")
        added = 0
        for block in blocks:
            lines = block.strip().split("\n")
            for i, line in enumerate(lines):
                found = stamp.search(line)
                if found:
                    hours, minutes, seconds, ms = (int(v or 0) for v in found.groups())
                    spoken = re.sub(r"<[^>]+>", "", " ".join(lines[i + 1:])).strip()
                    if spoken:
                        self.add(hours * 3600 + minutes * 60 + seconds + ms / 1000, "speech", spoken)
                        added += 1
                    break
        return added

    # ---- looking things up -----------------------------------------------
    def search(self, query: str, limit: int = 12) -> list[dict]:
        """The best matches in time order. Text that stayed on screen is one match, with its last time."""
        words = re.findall(r"\w+", query)
        if not words:
            return []
        rows = []
        for joiner in (" AND ", " OR "):
            rows = self.db.execute(
                "SELECT e.t, e.kind, e.text, e.x, e.y, e.w, e.h, e.mark FROM words "
                "JOIN entries e ON e.id = words.rowid WHERE words MATCH ? "
                "ORDER BY rank LIMIT ?", (joiner.join(f'"{w}"*' for w in words), limit * 25)).fetchall()
            if rows:
                break
        keys = ("t", "kind", "text", "x", "y", "w", "h", "mark")
        matches: dict[tuple, dict] = {}
        for row in rows:                       # best first
            r = dict(zip(keys, row))
            same = (r["kind"], " ".join(re.findall(r"\w+", r["text"].lower())))
            if same in matches:
                old = matches[same]
                last, seen = max(old["last"], r["t"]), old["seen"] + 1
                matches[same] = {**(r if r["t"] < old["t"] else old), "last": last, "seen": seen}
            elif len(matches) < limit:
                matches[same] = {**r, "last": r["t"], "seen": 1}
        return sorted(matches.values(), key=lambda r: r["t"])

    def original(self) -> Path:
        for path in self.folder.iterdir():
            if path.stem == "original":
                return path
        raise FileNotFoundError("This session has no saved original")

    def frame_at(self, t: float) -> np.ndarray:
        """The original frame showing at time t, at full resolution."""
        source = self.original()
        if source.is_dir():
            return read_image(screenshot_at(source, t))
        image = video_frame_at(source, t)
        if image is None:
            raise ValueError(f"Could not read the original at {clock(t)}")
        return image

    def crop_at(self, t: float, box: tuple[float, float, float, float]) -> np.ndarray:
        image = self.frame_at(t)
        height, width = image.shape[:2]
        x, y, w, h = box
        left, top = int(np.clip(x, 0, width - 1)), int(np.clip(y, 0, height - 1))
        right, bottom = int(np.clip(x + w, left + 1, width)), int(np.clip(y + h, top + 1, height))
        return image[top:bottom, left:right]
