"""Exact change pictures (on trial): only the line that changed, no unchanged background, no more pixels than needed.

A picture costs by its size, so hiding the background saves nothing. The picture itself has to get smaller.
"""

from __future__ import annotations

import cv2
import numpy as np

from .detector import Box, union

STYLES = ("context", "tight", "small", "pieces", "text")
EVEN = 0.3                       # share of a piece that has one brightness
EDGE = 4                         # pixels kept around the letters
SMALL_CAPITALS = 10              # capital letters are never made lower than this. 6 was read in tests, 5 was not
LEAST_SHRINK = 0.25
GAP = 6                          # between pieces on one sheet
SHEET = 560                      # width a sheet of pieces grows to before a new row starts
SURE = 80                        # the text reader's own certainty (0 to 100) from which its words replace a picture


def ink_of(area: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
    edges = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    return cv2.threshold(edges, 40, 255, cv2.THRESH_BINARY)[1]


def with_label(image: np.ndarray, box: Box, reach: int = 260) -> Box:
    """The changed words plus what stands just before them on the same line, such as "Total:"."""
    x, y, w, h = box
    if h > 80:                                 # a picture or a whole paragraph names itself
        return box
    left = max(0, x - reach)
    ink = ink_of(image[y:y + h, left:x + 1])
    if not ink.size:
        return box
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((1, 9), np.uint8)), connectivity=8)
    parts = sorted(((int(a), int(a + c)) for a, _, c, d, area in stats[1:] if d > 3 and area > 0.2 * c * d), key=lambda p: -p[1])
    edge, room = x - left, max(20, int(1.2 * h))
    for start, end in parts:
        if end < edge - room:
            break
        edge = min(edge, start)
    return left + edge, y, x + w - left - edge, h


def exact_box(image: np.ndarray, changed: Box, words: Box) -> Box:
    """Just around the words that changed. The changed pixels themselves are always inside."""
    height, width = image.shape[:2]
    x, y, w, h = union(changed, with_label(image, words))
    left, top = max(0, x - EDGE), max(0, y - EDGE)
    return left, top, min(width, x + w + EDGE) - left, min(height, y + h + EDGE) - top


def is_drawn(image: np.ndarray, before: np.ndarray, box: Box) -> bool:
    """Whether a piece is part of a screen (words, buttons, shapes on an even background) and not of a filmed picture."""
    x, y, w, h = box
    now, was = image[y:y + h, x:x + w], before[y:y + h, x:x + w]
    if not cv2.countNonZero(ink_of(now)) and not cv2.countNonZero(ink_of(was)):
        return False
    for piece in (now, was):
        gray = cv2.cvtColor(piece, cv2.COLOR_BGR2GRAY)
        counts = np.bincount(gray.ravel(), minlength=256)
        if np.convolve(counts, np.ones(3), "same").max() < EVEN * gray.size:      # film is never this even
            return False
    return True


def capitals(crop: np.ndarray) -> float:
    """How high capitals and digits are, or 0 when it does not look like text."""
    ink = ink_of(crop)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    high = sorted(int(h) - 2 for _, _, w, h, _ in stats[1:] if 7 <= h <= 90)      # touching letters count as one
    return float(np.percentile(high, 75)) if high else 0.0


def shrink_to(crop: np.ndarray, usual: float) -> float:
    """The smallest size at which the text stays readable. `usual` is for what holds no text."""
    letters = capitals(crop)
    return float(np.clip(SMALL_CAPITALS / letters, LEAST_SHRINK, 1.0)) if letters else min(1.0, usual)


def resized(crop: np.ndarray, factor: float) -> np.ndarray:
    if factor >= 0.95:
        return crop
    h, w = crop.shape[:2]
    return cv2.resize(crop, (max(1, round(w * factor)), max(1, round(h * factor))), interpolation=cv2.INTER_AREA)


def sheet_of(crops: list[np.ndarray]) -> np.ndarray:
    """Several pieces close together, in reading order, with a gray line between them."""
    rows, row, wide = [], [], 0
    limit = max(SHEET, max(c.shape[1] for c in crops))
    for n, crop in enumerate(crops):
        if row and wide + GAP + crop.shape[1] > limit:
            rows.append(row)
            row, wide = [], 0
        row.append(crop)
        wide += crop.shape[1] + GAP
    rows.append(row)
    width = max(sum(c.shape[1] for c in r) + GAP * (len(r) - 1) for r in rows)
    height = sum(max(c.shape[0] for c in r) for r in rows) + GAP * (len(rows) - 1)
    sheet = np.full((height, width, 3), 128, np.uint8)
    y = 0
    for r in rows:
        x = 0
        for crop in r:
            sheet[y:y + crop.shape[0], x:x + crop.shape[1]] = crop
            x += crop.shape[1] + GAP
        y += max(c.shape[0] for c in r) + GAP
    return sheet


FLAT = 4                     # levels of difference that video compression leaves within one colour


def emptied(crop: np.ndarray, before: np.ndarray) -> bool:
    """Only one flat colour is left, that of the background around what was there: it has only disappeared."""
    now, was = crop.reshape(-1, 3), before.reshape(-1, 3)
    if np.ptp(now, axis=0).max() > FLAT or np.ptp(was, axis=0).max() <= FLAT:
        return False
    around = np.concatenate([before[0], before[-1], before[:, 0], before[:, -1]])
    return bool(np.abs(np.median(around, axis=0) - np.median(now, axis=0)).max() <= FLAT)


def words_of(reader, crop: np.ndarray) -> tuple[str, float]:
    """(one line of text, how sure the reader is). Nothing when there is more to see than text."""
    if crop.shape[0] > 70 or not reader.tesseract:
        return "", 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    if np.median(gray) < 110:
        gray = 255 - gray
    if (cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[:, :, 1] > 90).mean() > 0.25:     # a colored area can mean something
        return "", 0.0
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    try:
        return reader.read_block(cv2.copyMakeBorder(gray, 14, 14, 14, 14, cv2.BORDER_REPLICATE))
    except (RuntimeError, OSError):            # then the picture is sent
        return "", 0.0
