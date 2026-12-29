"""A whole recording on a few pages: small labeled pictures, new on-screen words, and speech.

Everything comes from the backup, which looks at the recording at regular times. So this also works
for camera footage, where nearly every frame differs from the one before.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .backup import clock
from .frames import read_image
from .tokens import image_tokens, text_tokens

COLUMNS, ROWS = 3, 4             # pictures on one sheet
SMALL_COLUMNS, SMALL_ROWS = 5, 6                         # the same for a video with quick cuts
SMALL_WIDTH, SMALL_HEIGHT = 192, 144
ALIKE = 0.35                     # a look that differs less than this counts as shown
MOST_LOOKS = 6                   # pictures for one scene of a video with quick cuts
LEVELS = (0.04, 0.07, 0.11, 0.16, 0.22, 0.3, 0.4, 0.5, 0.62, 0.75, 0.88)
SCREEN_LETTERS = 180             # new on-screen words listed per scene
SPEECH_MARK = 60                 # seconds between times inside long speech


@dataclass
class Scene:
    number: int
    start: float
    end: float
    look: int                    # which thumbnail shows it best
    same_as: int = 0             # an earlier scene that looks the same
    words: list = field(default_factory=list)
    speech: list[tuple[float, str]] = field(default_factory=list)
    looks: list[int] = field(default_factory=list)       # all pictures to show, in time order


def feature(image: np.ndarray) -> np.ndarray:
    return cv2.resize(image, (24, 14), interpolation=cv2.INTER_AREA).astype(np.int16)


def difference(a: np.ndarray, b: np.ndarray) -> float:
    """The share of the picture that is different, from 0 to 1."""
    return float((np.abs(a - b).max(axis=2) > 18).mean())


def split(looks: list[np.ndarray], level: float) -> list[tuple[int, int]]:
    """First and last look of every scene. A scene ends when it has drifted too far from its start."""
    scenes, first = [], 0
    for i in range(1, len(looks)):
        if difference(looks[i], looks[first]) > level:
            scenes.append((first, i - 1))
            first = i
    return scenes + [(first, len(looks) - 1)]


def best_look(looks: list[np.ndarray], first: int, last: int) -> int:
    """The last calm look, because slides and drawings are most complete at the end."""
    for i in range(last, first, -1):
        if difference(looks[i], looks[i - 1]) < 0.1:
            return i
    return (first + last) // 2


def choose(looks: list[np.ndarray], times: list[float], end: float, pictures: int) -> list[Scene]:
    """As much visual detail as the number of pictures allows."""
    found: list[Scene] = []
    for level in LEVELS:
        found, shown = [], []
        parts = split(looks, level)
        if len(parts) > 2 * pictures:
            continue
        for first, last in parts:
            look = best_look(looks, first, last)
            same = next((s.number for s in shown if difference(looks[s.look], looks[look]) <= level), 0)
            scene = Scene(len(found) + 1, times[first], times[last + 1] if last + 1 < len(times) else end,
                          look, same)
            found.append(scene)
            if not same:
                shown.append(scene)
                if len(shown) > pictures:
                    break
        # Many short returns to a known view cost text, so they are limited too
        if len(shown) <= pictures and len(found) <= 2 * pictures:
            return found
    # Something new all the time, as in a game: evenly spread, and in each part the most typical look
    found, edges = [], np.linspace(0, len(looks), min(pictures, len(looks)) + 1).astype(int)
    for a, b in zip(edges, edges[1:]):
        middle = np.median(np.stack(looks[a:b]), axis=0)
        look = min(range(a, b), key=lambda i: float(np.abs(looks[i] - middle).mean()))
        found.append(Scene(len(found) + 1, times[a], times[b] if b < len(times) else end, look))
    return found


def add_looks(scenes: list[Scene], looks: list[np.ndarray], times: list[float]) -> bool:
    """When a video cuts often, one picture for each scene hides most of it. Then add the looks that
    differ most from those already shown. Returns whether that was needed."""
    stack, starts = np.stack(looks), [s.start for s in scenes[1:]] + [float("inf")]
    away = lambda i, area: (np.abs(stack[area] - stack[i]).max(axis=3) > 18).mean(axis=(1, 2))
    plans, hidden, first = [], 0, 0
    for scene, following in zip(scenes, starts):
        last = first
        while last < len(times) and times[last] < following - 0.001:
            last += 1
        area = slice(first, max(last, first + 1))
        shown, distance = [scene.look], away(scene.look, area)
        hidden += 0 if scene.same_as else int((distance >= ALIKE).sum())
        while len(shown) < MOST_LOOKS and distance.max() >= ALIKE:
            shown.append(first + int(distance.argmax()))
            distance = np.minimum(distance, away(shown[-1], area))
        plans.append(sorted(shown))
        first = last
    quick = hidden > 0.3 * len(looks)
    for scene, shown in zip(scenes, plans):
        scene.looks = shown if quick and not scene.same_as else [scene.look]
    return quick


def plain_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]{2,}", text.lower())


def readable(text: str) -> bool:
    """The text reader sees 'words' in faces and scenery. Those are mostly symbols and scraps."""
    letters = sum(c.isalnum() for c in text)
    return letters >= 4 and letters >= 0.8 * len(text.replace(" ", "")) and \
        any(len(w) >= 4 or w.isdigit() for w in plain_words(text))


def add_text(scenes: list[Scene], entries: list[tuple[float, str, str]]) -> None:
    """Give each scene its speech, and the on-screen words that were not there recently."""
    at = 0
    read: list[dict[str, list]] = [{} for _ in scenes]        # words -> [times read, text as it was read]
    for t, kind, text in entries:
        while at + 1 < len(scenes) and t >= scenes[at + 1].start - 0.001:
            at += 1
        if kind == "speech":
            scenes[at].speech.append((t, text))
        elif readable(text):
            line = read[at].setdefault(" ".join(plain_words(text)), [0, " ".join(text.split())[:90]])
            line[0] += 1
    recent: dict[str, int] = {}                # word -> the last scene it was seen in
    for scene, lines in zip(scenes, read):
        fresh = []
        for order, (key, (count, text)) in enumerate(lines.items()):
            words = key.split()
            new = [w for w in words if recent.get(w, -99) < scene.number - 8]
            # A misread scrap is short and read once. Real text is longer, or read the same way again
            worth = len(key) * min(count, 3)
            if len(new) > 0.4 * len(words) and worth >= 10:
                fresh.append((worth, order, text))
        size = 0
        for worth, order, text in sorted(fresh, reverse=True):
            if size + len(text) <= SCREEN_LETTERS:
                size += len(text)
                scene.words.append((order, text))
        scene.words = [text for _, text in sorted(scene.words)]
        recent.update((w, scene.number) for key in lines for w in key.split())


def describe(scene: Scene) -> str:
    text = f"#{scene.number} {clock(scene.start)[:-2]}-{clock(scene.end)[:-2]}"
    if scene.same_as:
        text += f" (looks like #{scene.same_as})"
    if scene.words:
        text += "\nNew on screen: " + " / ".join(scene.words)
    if scene.speech:
        said, mark = [], scene.start
        for t, words in scene.speech:
            if t - mark >= SPEECH_MARK:
                said.append(f"[{clock(t)[:-2]}]")
                mark = t
            said.append(words)
        text += "\nSaid: " + " ".join(" ".join(said).split())
    return text


def sheet(folder: Path, scenes: list[Scene], times: list[float], quick: bool = False) -> np.ndarray:
    """Small pictures side by side, each with its number and time."""
    tiles = []
    for scene in scenes:
        for look in scene.looks:
            tile = read_image(folder / "backup" / "thumbnails" / f"{int(times[look] * 1000):09d}.jpg")
            if quick:
                shrink = min(1.0, SMALL_WIDTH / tile.shape[1], SMALL_HEIGHT / tile.shape[0])
                tile = cv2.resize(tile, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
                tile = cv2.copyMakeBorder(tile, 0, 0, 0, max(0, 110 - tile.shape[1]), cv2.BORDER_CONSTANT,
                                          value=(0, 0, 0))                    # room for the label
            label = f"#{scene.number}  {clock(times[look])[:-2]}"
            tile = cv2.copyMakeBorder(tile, 18, 0, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
            cv2.putText(tile, label, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(tile)
    columns = min(max(SMALL_COLUMNS, 960 // tiles[0].shape[1]) if quick else COLUMNS, len(tiles))
    tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % columns)
    return np.vstack([np.hstack(tiles[i:i + columns]) for i in range(0, len(tiles), columns)])


@dataclass
class Page:
    """One sheet of pictures with the text that belongs to it."""
    first: int
    picture: np.ndarray | None
    text: str
    tokens: int


def overview(folder: Path, duration: float, pictures: int = 0, start: float = 0,
             end: float | None = None, tier: str = "high") -> list[Page]:
    end = duration if end is None else min(end, duration)
    db = sqlite3.connect(folder / "backup" / "index.db")
    try:
        times = [t for t, in db.execute("SELECT t FROM entries WHERE kind = 'thumbnail' ORDER BY t")]
        entries = db.execute("SELECT t, kind, text FROM entries WHERE kind IN ('speech', 'screen text') "
                             "AND t >= ? AND t <= ? ORDER BY t, id", (start - 0.001, end + 0.001)).fetchall()
    finally:
        db.close()
    inside = [t for t in times if start - 0.001 <= t <= end + 0.001] or \
        [t for t in times if t <= end][-1:] or times[:1]
    if not inside:
        return []
    chosen, pictures = pictures > 0, pictures or int(np.clip((end - start) / 45, 12, 120))
    looks = [feature(read_image(folder / "backup" / "thumbnails" / f"{int(t * 1000):09d}.jpg")) for t in inside]
    scenes = choose(looks, inside, end, pictures)
    scenes[0].start = min(scenes[0].start, max(0.0, start))
    quick = False
    if chosen:
        for scene in scenes:
            scene.looks = [scene.look]
    else:
        quick = add_looks(scenes, looks, inside)
    add_text(scenes, entries)

    room = SMALL_COLUMNS * SMALL_ROWS - MOST_LOOKS + 1 if quick else COLUMNS * ROWS
    pages, waiting = [], []
    for i, scene in enumerate(scenes):
        waiting.append(scene)
        new = [s for s in waiting if not s.same_as]
        if sum(len(s.looks) for s in new) >= room or i + 1 == len(scenes):
            picture = sheet(folder, new, inside, quick) if new else None
            text = "\n".join(map(describe, waiting))
            cost = text_tokens(text) + (image_tokens(picture.shape[1], picture.shape[0], tier) if new else 0)
            pages.append(Page(waiting[0].number, picture, text, cost))
            waiting = []
    return pages
