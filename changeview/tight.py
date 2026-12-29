"""A screen in one sharp picture without its empty space.

A model is charged for the size of a picture, not for what is in it. So wide empty rows and columns are cut down to narrow ones. Nothing
is moved and nothing is shrunk, which is what a real model needed: rearranged parts cost it more thinking than they saved. Every position
in the picture can be turned back into the exact place on the screen.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .tokens import TIERS, image_tokens, text_tokens

Box = tuple[int, int, int, int]
Strip = tuple[int, int]          # start on the screen, length
FAINT = 10                       # weakest difference between neighbouring pixels that still counts as something, 0-255
GAP = 12                         # empty pixels that stay between two things
MIN_SAVING = 0.1                 # below this share of the tokens, the whole screen is sent instead
SCALE_LINES = 5                  # this many evenly spaced lines with things across them make a scale, as in a calendar or a time chart

# Tested word for word with a real model; test again before changing it
NOTES = ("A {w}x{h} screen in its real order, at full sharpness. Wide empty stretches were cut down to narrow ones, so things are closer together than on the "
         "screen. Give positions as they are in this picture; ChangeView finds the place on the screen.")


@dataclass
class Shown:
    """A picture that was sent, and which part of the screen each of its pixels came from."""
    image: np.ndarray
    across: list[Strip]
    down: list[Strip]
    scale: float = 1.0           # below 1 only for screens larger than a model can take
    squeezed: bool = False

    @property
    def tokens(self) -> int:
        return image_tokens(self.image.shape[1], self.image.shape[0])

    def to_screen(self, x: float, y: float) -> tuple[float, float] | None:
        """The place on the screen that a place in this picture shows. None outside the picture."""
        found = []
        for v, strips in ((x / self.scale, self.across), (y / self.scale, self.down)):
            if not -1 <= v <= sum(n for _, n in strips) + 1:
                return None
            for start, n in strips:
                if v <= n or (start, n) == strips[-1]:
                    break
                v -= n
            found.append(min(max(start + v, start), start + n - 1))
        return found[0], found[1]

    def from_screen(self, x: float, y: float) -> tuple[float, float]:
        """Where a place on the screen is in this picture. For a place that was cut out: the seam it was cut at."""
        found = []
        for v, strips in ((x, self.across), (y, self.down)):
            before = 0
            for start, n in strips:
                if v < start + n:
                    before += max(0, v - start)
                    break
                before += n
            found.append(before * self.scale)
        return found[0], found[1]


# ---- what is on the screen ----------------------------------------------
def ink(image: np.ndarray) -> tuple[np.ndarray, dict[int, list[int]]]:
    """Every pixel next to a difference, also a faint one, without the long lines of frames and tables. And where those lines are:
    the x of the upright ones under 0, the y of the level ones under 1."""
    edges = cv2.morphologyEx(image, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).max(axis=2)
    mask = cv2.threshold(edges, FAINT, 1, cv2.THRESH_BINARY)[1]
    lines: dict[int, list[int]] = {}
    for axis, kernel in ((1, np.ones((1, 80), np.uint8)), (0, np.ones((48, 1), np.uint8))):
        lengths: dict[int, int] = {}
        for x, y, w, h, _ in cv2.connectedComponentsWithStats(cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel))[2][1:]:
            if min(w, h) <= 6:
                mask[y:y + h, x:x + w] = 0
                place = int(x + w // 2 if axis == 0 else y + h // 2)
                lengths[place] = lengths.get(place, 0) + int(max(w, h))
        lines[axis] = sorted(place for place, length in lengths.items() if length >= 150)
    return mask, lines


def photos(image: np.ndarray, block: int = 16) -> list[Box]:
    """Areas without a plain background: photos, video, drawings with shading. Behind text there is nearly always one flat color."""
    height, width = (v // block * block for v in image.shape[:2])
    if not height or not width:
        return []
    fine = (image[:height, :width] >> 1).astype(np.int32)
    key = (fine[..., 0] << 14) | (fine[..., 1] << 7) | fine[..., 2]
    cells = np.sort(key.reshape(height // block, block, width // block, block).swapaxes(1, 2).reshape(-1, block * block), axis=1)
    k = block * block * 3 // 10                # one color fills 30% when some value equals the one that many places on
    flat = (cells[:, k:] == cells[:, :-k]).any(axis=1).reshape(height // block, width // block)
    busy = cv2.morphologyEx((~flat).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    busy = cv2.morphologyEx(busy, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return [(int(x) * block, int(y) * block, int(w) * block, int(h) * block) for x, y, w, h, area in cv2.connectedComponentsWithStats(busy)[2][1:]
            if w * block >= 80 and h * block >= 60 and area > 0.6 * w * h]


def find_things(image: np.ndarray, mask: np.ndarray) -> list[Box]:
    """Boxes around everything on the screen: lines of text, icons, photos."""
    height, width = mask.shape
    pictures = [(max(0, x - 16), max(0, y - 16), w + 32, h + 32) for x, y, w, h in photos(image)]
    for x, y, w, h in pictures:
        mask[y:y + h, x:x + w] = 0
    _, names, stats, _ = cv2.connectedComponentsWithStats(mask)
    _, line_names, line_stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8)))
    ys, xs = np.nonzero(mask)
    solid: dict[int, int] = {}                 # how many real parts each line has, apart from specks
    for line, part in np.unique(np.stack([line_names[ys, xs], names[ys, xs]]), axis=1).T:
        solid[int(line)] = solid.get(int(line), 0) + int(stats[part][4] > 10)
    things = []
    for i, (x, y, w, h, area) in enumerate(line_stats):
        if i == 0 or area < 6 or w < 3 and h < 3:
            continue
        x, y, w, h = int(x), int(y), int(w), int(h)
        if h <= 90 and not (w > 90 and h > 60):
            if not solid.get(i):
                continue
            if solid[i] == 1 and w <= 18 and h <= 18 and np.ptp(image[y:y + h, x:x + w].reshape(-1, 3), axis=0).max() < 40:
                continue                       # the round corner of a pale box, not something to read
        things.append((x, y, w, h))
    return things + [(x, y, min(w, width - x), min(h, height - y)) for x, y, w, h in pictures]


# ---- scales --------------------------------------------------------------
def even_run(places: list[int]) -> list[int]:
    """The longest row of evenly spaced places among these."""
    best: list[int] = []
    tried = set()
    for i, first in enumerate(places):
        for second in places[i + 1:]:
            step = second - first
            if step > 400:
                break
            if step < 24 or (first, second) in tried:
                continue
            run = [first, second]
            while near := [p for p in places if abs(p - run[-1] - step) <= 2]:
                tried.add((run[-1], near[0]))
                run.append(near[0])
            if len(run) > len(best):
                best = run
    return best


def crossed(image: np.ndarray, run: list[int], axis: int) -> bool:
    """Whether things lie across some of the lines, like the bars of a time chart. The rows of a table stay between its lines, and a
    colored row crosses all of them."""
    turned = image if axis == 0 else image.swapaxes(0, 1)
    size, over = turned.shape[1], []
    for place in run[1:-1]:
        if not 8 <= place < size - 8:
            continue
        before, after = turned[:, place - 8].astype(np.int16), turned[:, place + 8].astype(np.int16)
        plain = np.median(before, axis=0)
        over.append((np.abs(before - after).max(axis=1) < 12) & (np.abs(before - plain).max(axis=1) >= 20))
    if not over:
        return False
    count = np.sum(over, axis=0)
    some = np.concatenate([[0], ((count > 0) & (count < len(over))).astype(np.int8), [0]])
    starts, ends = np.flatnonzero(np.diff(some) == 1), np.flatnonzero(np.diff(some) == -1)
    return int(np.sum(ends - starts >= 8)) >= 3


# ---- the picture ---------------------------------------------------------
def strips(spans: list[tuple[int, int]], end: int) -> list[Strip]:
    """What to keep along one side: everything with something on it, and at most GAP pixels of each empty stretch."""
    keep: list[list[int]] = []
    for a, b in sorted(spans):
        a, b = max(0, a - GAP // 2), min(end, b + GAP // 2)
        if keep and a <= keep[-1][1]:
            keep[-1][1] = max(keep[-1][1], b)
        else:
            keep.append([a, b])
    return [(a, b - a) for a, b in keep]


def with_scale(image: np.ndarray, axis: int, lines: list[int], spans: list[tuple[int, int]], end: int) -> list[Strip]:
    """The strips to keep along one side. Where evenly spaced lines form a scale, all of it stays, or equal weeks would look unequal."""
    kept = strips(spans, end)
    run = even_run(lines)
    if len(run) < SCALE_LINES:
        return kept
    left = [sum(min(n, max(0, place - a)) for a, n in kept) for place in run]
    gaps = np.diff(left)
    if gaps.max() - gaps.min() <= 0.1 * (run[1] - run[0]) or not crossed(image, run, axis):
        return kept
    return strips(spans + [(run[0], run[-1])], end)


def fitting(width: int, height: int, tier: str) -> float:
    """How far a picture must be shrunk so that the model does not shrink it itself. That would put all positions wrong."""
    edge, most = TIERS[tier]
    scale = min(1.0, edge / max(width, height))
    while -(-round(width * scale) // 28) * -(-round(height * scale) // 28) > most:
        scale *= 0.995
    return scale


def taken(image: np.ndarray, across: list[Strip], down: list[Strip], tier: str, squeezed: bool = False) -> Shown:
    rows = np.concatenate([image[y:y + n] for y, n in down])
    part = np.concatenate([rows[:, x:x + n] for x, n in across], axis=1)
    height, width = part.shape[:2]
    scale = fitting(width, height, tier)
    if scale < 1:
        part = cv2.resize(part, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    return Shown(part, across, down, scale, squeezed)


def whole(image: np.ndarray, tier: str = "high") -> Shown:
    """The full screen, as sharp as the model can take it."""
    return taken(image, [(0, image.shape[1])], [(0, image.shape[0])], tier)


def tight(image: np.ndarray, tier: str = "high") -> Shown:
    """The screen without its empty space, or the full screen when that saves too little."""
    height, width = image.shape[:2]
    full = whole(image, tier)
    mask, lines = ink(image)
    things = find_things(image, mask)
    if not things:
        return full
    across = with_scale(image, 0, lines[0], [(x, x + w) for x, _, w, _ in things], width)
    down = with_scale(image, 1, lines[1], [(y, y + h) for _, y, _, h in things], height)
    shown = taken(image, across, down, tier, True)
    cost = image_tokens(shown.image.shape[1], shown.image.shape[0], tier) + text_tokens(NOTES.format(w=width, h=height))
    return shown if cost <= (1 - MIN_SAVING) * image_tokens(full.image.shape[1], full.image.shape[0], tier) else full
