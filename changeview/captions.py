"""A moving video in brief: one small picture for every camera shot, and burned-in captions as text.

Moving footage changes everywhere all the time, so "only what changed" saves nothing there. Two things
work better. Captions hold still while the picture behind them moves, so their letters can be separated and
read once each. And one picture shows a whole shot. Everything here works from the original video.
"""

from __future__ import annotations

import difflib
import os
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .backup import clock
from .overview import difference, feature
from .textreader import TextReader
from .tokens import image_tokens, text_tokens

LOOKS_PER_SECOND = 6
LONGEST_SIDE = 1280              # looks are made smaller than this before anything else
KINDS = ("white", "colored", "dark", "bare")
WIDE, SMALL = np.ones((9, 9), np.uint8), np.ones((3, 3), np.uint8)


@dataclass
class Caption:
    t: float
    text: str
    sure: float                  # 0 to 100, from the text reader


@dataclass
class Part:
    """One sheet of pictures, and the captions from its first picture up to the next sheet."""
    start: float
    picture: np.ndarray
    text: str
    tokens: int


def plain(text: str) -> str:
    return "".join(c for c in text.lower() if c.isalnum())


def whole_letters(ink: np.ndarray, around: np.ndarray) -> np.ndarray:
    """Keep the blobs that have the other tone along most of their edge, and are not too big for a letter."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if count < 2 or count > 60000:
        return np.zeros_like(ink)
    ring = (cv2.dilate(ink, SMALL) > 0) & (ink == 0)
    owner = cv2.dilate(labels.astype(np.uint16), SMALL)[ring]
    near = cv2.dilate(around, WIDE)[ring] > 0
    share = np.bincount(owner[near], minlength=count) / np.maximum(1, np.bincount(owner, minlength=count))
    keep = ((share > 0.7) & (stats[:, cv2.CC_STAT_HEIGHT] < 0.14 * ink.shape[0])
            & (stats[:, cv2.CC_STAT_WIDTH] < 0.3 * ink.shape[1]) & (stats[:, cv2.CC_STAT_AREA] > 5))
    keep[0] = False
    return keep[labels].astype(np.uint8)


def letters(image: np.ndarray) -> list[np.ndarray]:
    """Guesses at which pixels are caption letters: white with a dark outline, shadow or box; brightly
    colored with one; dark on light; and white without any outline."""
    blue, green, red = cv2.split(image)
    low = cv2.min(cv2.min(blue, green), red)
    high = cv2.max(cv2.max(blue, green), red)
    gray = cv2.subtract(high, low) < 45
    dark, light = (high < 80).astype(np.uint8), ((low > 195) & gray).astype(np.uint8)
    return [whole_letters(light, dark), whole_letters(((high > 195) & ~gray).astype(np.uint8), dark),
            whole_letters((high < 110).astype(np.uint8), light),
            whole_letters(light, (low < 130).astype(np.uint8))]


def colors(image: np.ndarray) -> np.ndarray:
    small = cv2.cvtColor(cv2.resize(image, (160, 160)), cv2.COLOR_BGR2HSV)
    counts = cv2.calcHist([small], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256])
    return cv2.normalize(counts, None).flatten().astype(np.float32)


class Look:
    """What is kept of one moment. Whole pictures would fill the memory."""

    def __init__(self, t: float, image: np.ndarray, tile: tuple[int, int], captions: bool):
        self.t = t
        self.feature, self.colors = feature(image), colors(image)
        self.letters = [zlib.compress(np.packbits(m).tobytes(), 1) for m in letters(image)] if captions else []
        self.tile = cv2.imencode(".jpg", cv2.resize(image, tile, interpolation=cv2.INTER_AREA),
                                 [cv2.IMWRITE_JPEG_QUALITY, 92])[1]

    def mask(self, kind: int, height: int, width: int) -> np.ndarray:
        bits = np.frombuffer(zlib.decompress(self.letters[kind]), np.uint8)
        return np.unpackbits(bits, count=height * width).reshape(height, width)


def find_shots(looks: list[Look]) -> list[tuple[int, int, int]]:
    """(first look, last look, calmest look) of every shot. A cut is a jump that is large compared with the
    movement around it. When everything moves fast, only the colors tell: movement hardly changes them."""
    pairs = list(zip(looks, looks[1:]))
    step = np.array([0.0] + [difference(a.feature, b.feature) for a, b in pairs])
    color = np.array([0.0] + [cv2.compareHist(a.colors, b.colors, cv2.HISTCMP_BHATTACHARYYA) for a, b in pairs])
    cuts = [0]
    for i in range(1, len(looks)):
        near = slice(max(1, i - 4), i + 5)
        jumped = step[i] > 0.45 and step[i] > 1.5 * np.median(step[near]) and color[i] > 0.3
        recolored = color[i] > 0.5 and color[i] > 3 * np.median(color[near])
        if (jumped or recolored) and i - cuts[-1] >= 0.4 * LOOKS_PER_SECOND:
            cuts.append(i)
    shots = []
    for a, b in zip(cuts, cuts[1:] + [len(looks)]):
        b, edge = b - 1, (b - 1 - a) // 4
        after = np.append(step, 0)
        shots.append((a, b, min(range(a + edge, b - edge + 1), key=lambda i: step[i] + after[i + 1])))
    return shots


def read_captions(looks: list[Look], kind: int, height: int, width: int, reader: TextReader) -> list[Caption]:
    """The captions, if their letters are of this kind. Empty when these are no letters."""
    rows = np.mean([look.mask(kind, height, width).sum(1) > 12 for look in looks[::3]], 0)
    tall = max(40, height // 18)
    middle = int(np.argmax(np.convolve(rows, np.ones(tall), "same")))       # where letters sit most often
    if rows[max(0, middle - tall // 2):middle + tall // 2].mean() < 0.15:
        return []
    area = slice(max(0, middle - tall), min(height, middle + tall))
    strips = [look.mask(kind, height, width)[area].copy() for look in looks]
    groups: list[list[int]] = []                                            # looks with the same letters
    for i, strip in enumerate(strips):
        if strip.sum() < 150:
            continue
        if groups and groups[-1][-1] == i - 1 and \
                (strip & strips[i - 1]).sum() > 0.6 * (strip | strips[i - 1]).sum():
            groups[-1].append(i)
        else:
            groups.append([i])

    def read(group: list[int]) -> tuple[str, float]:
        # Letters stay in place while the background moves, so an average leaves mostly letters
        steady = np.mean([strips[i] for i in group], 0) >= 0.5
        if steady[0].any() or steady[-1].any():     # a line is cut through, so go on until it is whole
            some = group[::max(1, len(group) // 12)]
            whole = np.mean([looks[i].mask(kind, height, width) for i in some], 0) >= 0.5
            top, low = area.start, area.stop
            while top > 0 and area.start - top < tall and whole[top].any():
                top -= 1
            while low < height and low - area.stop < tall and whole[low - 1].any():
                low += 1
            steady = whole[top:low]
        ink = cv2.resize(255 - steady.astype(np.uint8) * 255, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        return reader.read_block(cv2.copyMakeBorder(ink, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255))

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        sample = groups[::max(1, len(groups) // 8)][:8]                     # are these letters at all?
        good = sum(sure >= 70 and len(plain(text)) >= 3 for text, sure in pool.map(read, sample))
        if good < 0.4 * max(1, len(sample)):
            return []
        found = list(pool.map(read, groups))
    captions: list[Caption] = []
    for group, (text, sure) in zip(groups, found):
        if len(plain(text)) < 2 or sure < 40:
            continue
        last = captions[-1] if captions else None
        if last and difflib.SequenceMatcher(None, plain(last.text), plain(text)).ratio() > 0.8:
            if sure > last.sure:                                            # the same caption, read better
                last.text, last.sure = text, sure
            continue
        captions.append(Caption(looks[group[0]].t, text, sure))
    return captions


def read_blocks(looks: list[Look], kind: int, height: int, width: int, reader: TextReader) -> list[Caption]:
    """Captions that do not keep to one height: every block of letters that holds still, wherever it is."""
    near = np.ones((max(3, height // 45), max(3, width // 16)), np.uint8)
    tracks: list[dict] = []
    recent: list[dict] = []
    before = looks[0].mask(kind, height, width)
    for i in range(1, len(looks)):
        now = looks[i].mask(kind, height, width)
        steady, before = now & before, now
        if steady.sum() < 150:
            continue
        recent = [track for track in recent if track["last"] >= i - 2]
        _, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(steady, near))
        for x, y, w, h, _ in stats[1:]:
            block = steady[y:y + h, x:x + w]
            if block.sum() < 150 or w < 0.1 * width or h > 0.25 * height:
                continue
            for track in recent:
                a, b, c, d = track["place"]
                if x < a + c and a < x + w and y < b + d and b < y + h:
                    left, top, right, low = min(x, a), min(y, b), max(x + w, a + c), max(y + h, b + d)
                    one = np.zeros((low - top, right - left), np.uint8)
                    other = one.copy()
                    one[y - top:y - top + h, x - left:x - left + w] = block
                    other[b - top:b - top + d, a - left:a - left + c] = track["block"]
                    if (one & other).sum() > 0.6 * (one | other).sum():
                        track["last"] = i
                        track["seen"].append(i)
                        break
            else:
                recent.append({"place": (x, y, w, h), "block": block.copy(), "last": i, "seen": [i - 1, i]})
                tracks.append(recent[-1])
    # Words that never leave are a logo, and letters that hold still for a moment only are scenery
    tracks = [k for k in tracks if 3 <= len(k["seen"]) and (len(k["seen"]) < 0.6 * len(looks) or len(looks) < 60)]

    def read(track: dict) -> tuple[str, float]:
        x, y, w, h = track["place"]
        total = sum(looks[i].mask(kind, height, width)[y:y + h, x:x + w].astype(np.uint16) for i in track["seen"])
        ink = cv2.resize(255 - (total * 2 >= len(track["seen"])).astype(np.uint8) * 255, None, fx=2, fy=2,
                         interpolation=cv2.INTER_CUBIC)
        return reader.read_block(cv2.copyMakeBorder(ink, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255))

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        # Scenery makes many blocks. The longest ones are read first, and tell whether these are words at all
        tracks.sort(key=lambda k: -len(k["seen"]))
        found = list(pool.map(read, tracks[:12]))
        if sum(sure >= 70 and len(plain(text)) >= 4 for text, sure in found) < min(3, len(tracks)):
            return []
        tracks = tracks[:max(12, 2 * len(looks) // LOOKS_PER_SECOND)]
        found += pool.map(read, tracks[12:])
    captions: list[Caption] = []
    for track, (text, sure) in sorted(zip(tracks, found), key=lambda f: (f[0]["seen"][0], f[0]["place"][1])):
        if len(plain(text)) < 4 or sure < 70:
            continue
        same = next((c for c in captions[-3:]
                     if difflib.SequenceMatcher(None, plain(c.text), plain(text)).ratio() > 0.8), None)
        if same is None:
            captions.append(Caption(looks[track["seen"][0]].t, text, sure))
        elif sure > same.sure:
            same.text, same.sure = text, sure
    return captions


def confident(captions: list[Caption]) -> int:
    return sum(len(plain(c.text)) for c in captions if c.sure >= 80)


def draw(looks: list[Look], shown: list[int], columns: int) -> np.ndarray:
    """Small pictures side by side, each with its time."""
    tiles = []
    for i in shown:
        tile = cv2.copyMakeBorder(cv2.imdecode(looks[i].tile, cv2.IMREAD_COLOR), 22, 0, 0, 0,
                                  cv2.BORDER_CONSTANT, value=(0, 0, 0))
        cv2.putText(tile, clock(looks[i].t), (4, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1,
                    cv2.LINE_AA)
        tiles.append(tile)
    columns = min(columns, len(tiles))
    tiles += [np.zeros_like(tiles[0])] * (-len(tiles) % columns)
    return np.vstack([np.hstack(tiles[i:i + columns]) for i in range(0, len(tiles), columns)])


def length_of(video: Path) -> float:
    feed = cv2.VideoCapture(str(video))
    try:
        return feed.get(cv2.CAP_PROP_FRAME_COUNT) / (feed.get(cv2.CAP_PROP_FPS) or 30)
    finally:
        feed.release()


def shots_and_captions(video: Path, start: float, end: float, tier: str = "high",
                       on_progress: Callable[[float], None] | None = None) -> list[Part]:
    """The shots and captions between two times, in time order."""
    feed = cv2.VideoCapture(str(video))
    if not feed.isOpened():
        raise ValueError("The kept original video could not be opened.")
    reader, looks, due, height, width = TextReader(), [], start, 0, 0
    columns, rows, tile = 3, 4, (480, 270)
    pool, waiting = ThreadPoolExecutor(min(4, os.cpu_count() or 1)), []
    try:
        rate = feed.get(cv2.CAP_PROP_FPS) or 30
        n = max(0, int(start * rate))
        if n:
            feed.set(cv2.CAP_PROP_POS_FRAMES, n)
        while n / rate <= end and feed.grab():
            t, n = n / rate, n + 1
            if t < due - 1e-6:
                continue
            due += 1 / LOOKS_PER_SECOND
            good, image = feed.retrieve()
            if not good:
                continue
            shrink = min(1.0, LONGEST_SIDE / max(image.shape[:2]))
            if shrink < 1:
                image = cv2.resize(image, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
            if not height:
                height, width = image.shape[:2]
                if height > width:
                    columns, rows, tile = 8, 2, (180, round(180 * height / width))
                else:
                    tile = (480, round(480 * height / width))
            waiting.append(pool.submit(Look, t, image, tile, reader.available))
            if len(waiting) >= 8:              # whole pictures are large, so only a few wait at a time
                looks.append(waiting.pop(0).result())
            if on_progress:
                on_progress(t)
        looks += [look.result() for look in waiting]
    finally:
        pool.shutdown()
        feed.release()
    if not looks:
        return []
    shots = find_shots(looks)
    captions: list[Caption] = []
    if reader.available:
        tries = [read_captions(looks, kind, height, width, reader) for kind in range(len(KINDS))]
        captions = max(tries, key=confident)
        if len(captions) < (looks[-1].t - looks[0].t) / 12:     # hardly any: they may move around the picture
            tries = [read_blocks(looks, kind, height, width, reader) for kind in range(len(KINDS))]
            captions = max([captions, *tries], key=confident)
    shown = []
    for a, b, calm in shots:
        shown.append(calm)
        if looks[b].t - looks[a].t > 6:                                     # a long shot can end differently
            shown.append(a + (b - a) * 7 // 8)
    parts = []
    for n in range(0, len(shown), columns * rows):
        some, following = shown[n:n + columns * rows], shown[n + columns * rows:]
        begin = looks[some[0]].t if n else start
        until = looks[following[0]].t if following else float("inf")
        text = "\n".join(f"{clock(c.t)} {c.text}" + (" (?)" if c.sure < 80 else "")
                         for c in captions if begin <= c.t < until)
        picture = draw(looks, some, columns)
        parts.append(Part(begin, picture, text,
                          text_tokens(text) + image_tokens(picture.shape[1], picture.shape[0], tier)))
    return parts
