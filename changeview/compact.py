"""Empty-space remover: packs the parts of a screen that hold something onto a smaller picture.

The empty areas are not lost. Written notes give the background color, the colored boxes, the
long lines and where every piece belongs, which is enough to rebuild the screen. Before a packed
picture is used, it IS rebuilt from those notes and compared with the real screen. If something
is missing, or if it would not save anything, the caller gets None and sends a normal picture.

Positions in the notes are in small-picture pixels, the same as everywhere else in ChangeView.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .tokens import image_tokens, text_tokens

Box = tuple[int, int, int, int]
LABEL = 18                       # room for the number beside each piece
GROUPINGS = ((25, 5), (41, 7), (41, 21), (71, 27), (101, 45))   # how eagerly parts are joined
MAX_WRONG_AREA = 0.005           # how far the rebuilt screen may be off before it is refused
MAX_MISSING = 0.02

LEGEND = ("Whole screen with its empty space taken out. The picture holds numbered pieces, each to "
          "the right of its red or blue number, not in their real places. Use these notes to place "
          "them. All positions are pixels of a {width}x{height} screen, from the top left. Thin outlines "
          "around boxes are not listed.")


@dataclass
class CompactPicture:
    image: np.ndarray            # the packed pieces
    notes: str                   # how to put the screen back together
    pieces: int
    tokens: int                  # picture and notes together
    wrong_area: float            # share of the rebuilt screen with the wrong color
    missing: float               # share of the text and icon edges that got lost


@dataclass
class _Area:
    box: Box                     # original pixels
    color: np.ndarray


def _hex(color: np.ndarray) -> str:
    return "#%02x%02x%02x" % (int(color[2]), int(color[1]), int(color[0]))


def _flat_colors(image: np.ndarray, limit: int = 14) -> list[tuple[np.ndarray, np.ndarray]]:
    """The main flat colors with a mask for each, most common first. Tolerates video noise."""
    shifted = (image >> 2).astype(np.int32)
    key = (shifted[..., 0] << 12) | (shifted[..., 1] << 6) | shifted[..., 2]
    counts = np.bincount(key.ravel(), minlength=1 << 18)
    palette: list[np.ndarray] = []
    for k in np.argsort(-counts)[:60]:
        if counts[k] < 0.001 * key.size or len(palette) >= limit:
            break
        rows, cols = np.nonzero(key[::2, ::2] == k)
        if not len(rows):
            continue
        color = np.median(image[rows * 2, cols * 2], axis=0)
        if all(np.abs(color - p).max() > 3 for p in palette):
            palette.append(color)
    result = []
    taken = np.zeros(image.shape[:2], np.uint8)
    for color in palette:
        low, high = np.clip(color - 5, 0, 255), np.clip(color + 5, 0, 255)
        mask = cv2.inRange(image, low, high)
        mask[taken > 0] = 0
        taken |= mask
        result.append((color.astype(np.uint8), mask))
    result.sort(key=lambda item: -cv2.countNonZero(item[1]))
    return result


def _boxes(colors, background: int) -> list[_Area]:
    found = []
    for i, (color, mask) in enumerate(colors):
        if i == background:
            continue
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 25), np.uint8))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
            if area > 3000 and area > 0.8 * w * h:
                found.append(_Area((int(x), int(y), int(w), int(h)), color))
    return sorted(found, key=lambda a: -a.box[2] * a.box[3])      # big ones are painted first


def _is_outline(line: Box, boxes: list[_Area], slack: int = 9) -> bool:
    x, y, w, h = line
    for area in boxes:
        X, Y, W, H = area.box
        if w > h and X - slack <= x and x + w <= X + W + slack \
                and min(abs(y - Y), abs(y + h - Y - H)) < slack:
            return True
        if h >= w and Y - slack <= y and y + h <= Y + H + slack \
                and min(abs(x - X), abs(x + w - X - W)) < slack:
            return True
    return False


def _difference(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    diff = cv2.absdiff(a, b)
    return cv2.max(cv2.max(diff[..., 0], diff[..., 1]), diff[..., 2])


def _lines(image: np.ndarray, painted: np.ndarray) -> list[_Area]:
    """Long thin lines that the boxes do not explain."""
    mask = cv2.threshold(_difference(image, painted), 6, 1, cv2.THRESH_BINARY)[1]
    found = []
    for kernel, thickness in ((np.ones((1, 90), np.uint8), 3), (np.ones((90, 1), np.uint8), 2)):
        runs = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        for part in cv2.connectedComponentsWithStats(runs)[2][1:]:
            x, y, w, h = (int(v) for v in part[:4])
            if part[thickness] <= 4:
                found.append(_Area((x, y, w, h), image[y + h // 2, x + w // 2].copy()))
    return found


def _paint(canvas: np.ndarray, areas: list[_Area]) -> None:
    for area in areas:
        x, y, w, h = area.box
        canvas[y:y + h, x:x + w] = area.color


def _pieces(mask: np.ndarray, grouping: tuple[int, int]) -> list[Box]:
    height, width = mask.shape
    joined = cv2.dilate(mask, np.ones(grouping[::-1], np.uint8))
    boxes: list[Box] = []
    for x, y, w, h, _ in cv2.connectedComponentsWithStats(joined)[2][1:]:
        part = mask[y:y + h, x:x + w]
        if cv2.countNonZero(part) < 12:
            continue
        bx, by, bw, bh = cv2.boundingRect(part)
        left, top = max(0, x + bx - 2), max(0, y + by - 2)
        boxes.append((int(left), int(top), int(min(width, x + bx + bw + 2) - left),
                      int(min(height, y + by + bh + 2) - top)))

    def inside(a: Box, b: Box) -> bool:
        return a != b and b[0] <= a[0] and b[1] <= a[1] and \
            a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]
    boxes = [b for b in dict.fromkeys(boxes) if not any(inside(b, other) for other in boxes)]
    return sorted(boxes, key=lambda b: (b[1] // 24, b[0]))        # reading order


def _pack(crops: list[np.ndarray], background: np.ndarray, tier: str):
    """Put the crops on shelves, trying many widths and keeping the cheapest sheet."""
    order = sorted(range(len(crops)), key=lambda i: (-crops[i].shape[0], -crops[i].shape[1]))
    widest = max(c.shape[1] for c in crops) + LABEL
    best = None
    for sheet_width in range(max(280, -(-widest // 28) * 28), max(1484, widest + 29), 28):
        x = y = shelf = 0
        places = []
        for i in order:
            h, w = max(crops[i].shape[0], 11), crops[i].shape[1] + LABEL
            if x + w > sheet_width:
                x, y, shelf = 0, y + shelf + 1, 0
            places.append((i, x, y))
            x, shelf = x + w + 2, max(shelf, h)
        cost = image_tokens(sheet_width, y + shelf, tier)
        if best is None or cost < best[0]:
            best = cost, sheet_width, y + shelf, places
    _, sheet_width, sheet_height, places = best
    sheet = np.empty((sheet_height, sheet_width, 3), np.uint8)
    sheet[:] = background
    ink = (0, 0, 220) if int(background.sum()) > 380 else (255, 190, 120)
    for i, x, y in places:
        h, w = crops[i].shape[:2]
        sheet[y:y + h, x + LABEL:x + LABEL + w] = crops[i]
        cv2.putText(sheet, str(i + 1), (x, y + min(max(h, 11), 18) // 2 + 4),
                    cv2.FONT_HERSHEY_PLAIN, 0.75, ink, 1, cv2.LINE_AA)
    return sheet


def _spacing(values: list[int]) -> str:
    """Evenly spaced positions become a rule instead of a list."""
    values = sorted(set(values))
    gaps = np.diff(values)
    if len(values) > 4 and gaps.max() - gaps.min() <= 2:
        return f"{values[0]} to {values[-1]} every {np.mean(gaps):.4g}"
    return " ".join(map(str, values))


def _write_notes(background, boxes, lines, pieces, factor, size) -> str:
    def small(value: float) -> int:
        return round(value * factor)
    text = [LEGEND.format(width=size[0], height=size[1]), f"Background {_hex(background)}."]
    groups: dict[tuple, list[int]] = {}
    for area in boxes:
        x, y, w, h = area.box
        groups.setdefault((_hex(area.color), small(x), small(w), small(h)), []).append(small(y))
    if groups:
        text.append("Boxes: " + "; ".join(
            f"{c} x{x} w{w} h{h} y {_spacing(ys)}" for (c, x, w, h), ys in groups.items()) + ".")
    groups = {}
    for area in lines:
        x, y, w, h = area.box
        shade = "#" + "".join("%x" % min(15, round(int(v) / 17)) for v in area.color[::-1])
        key = (shade, "across", small(x), small(x + w)) if w > h else \
            (shade, "down", small(y), small(y + h))
        groups.setdefault(key, []).append(small(y if w > h else x))
    if groups:
        text.append("Lines: " + "; ".join(
            f"{c} {way} {a}-{b} at {_spacing(at)}" for (c, way, a, b), at in groups.items()) + ".")
    text.append("Top left corner (x y) of pieces 1, 2, 3...: " +
                ", ".join(f"{small(x)} {small(y)}" for x, y, _, _ in pieces) + ".")
    return " ".join(text)


def _rebuild(size, background, boxes, lines, pieces, crops, factor) -> np.ndarray:
    """The screen as it can be reconstructed from the notes and pieces alone."""
    width, height = size
    canvas = np.empty((height, width, 3), np.uint8)
    canvas[:] = background
    for area in boxes + lines:
        x, y, w, h = area.box
        left, top = min(width - 1, round(x * factor)), min(height - 1, round(y * factor))
        canvas[top:max(top + 1, round((y + h) * factor)),
               left:max(left + 1, round((x + w) * factor))] = area.color
    for (x, y, _, _), crop in zip(pieces, crops):
        spot = canvas[round(y * factor):, round(x * factor):][:crop.shape[0], :crop.shape[1]]
        spot[:] = crop[:spot.shape[0], :spot.shape[1]]
    return canvas


def _compare(real: np.ndarray, rebuilt: np.ndarray) -> tuple[float, float]:
    """(share of the screen with the wrong color, share of text and icon edges that are missing).

    A shift of a pixel or two does not count, and neither do thin faint outlines around boxes.
    """
    around = np.ones((5, 5), np.uint8)
    wrong = np.zeros(real.shape[:2], np.uint8)
    for a, b in ((real, rebuilt), (rebuilt, real)):
        low = cv2.subtract(cv2.erode(b, around), (5, 5, 5, 0))
        high = cv2.add(cv2.dilate(b, around), (5, 5, 5, 0))
        for channel in range(3):
            value = a[..., channel]
            wrong[(value < low[..., channel]) | (value > high[..., channel])] = 1
    wrong = cv2.morphologyEx(wrong, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))

    def edges(picture: np.ndarray, strength: int) -> np.ndarray:
        gradient = cv2.morphologyEx(picture, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
        return cv2.threshold(gradient.max(axis=2), strength, 1, cv2.THRESH_BINARY)[1]
    needed = edges(real, 40)
    present = cv2.dilate(edges(rebuilt, 15), around)
    missing = cv2.countNonZero(cv2.subtract(needed, present)) / max(1, cv2.countNonZero(needed))
    return cv2.countNonZero(wrong) / wrong.size, missing


def _attempt(image, small, colors, background_index, factor, tier):
    background = colors[background_index][0]
    boxes = _boxes(colors, background_index)
    painted = np.empty_like(image)
    painted[:] = background
    _paint(painted, boxes)
    lines = _lines(image, painted)
    outlines = [a for a in lines if _is_outline(a.box, boxes)]
    lines = [a for a in lines if not _is_outline(a.box, boxes)]
    _paint(painted, lines)
    mask = cv2.threshold(_difference(image, painted), 24, 1, cv2.THRESH_BINARY)[1]
    for area in lines + outlines:
        x, y, w, h = area.box
        mask[max(0, y - 1):y + h + 1, max(0, x - 1):x + w + 1] = 0
    for kernel in (np.ones((1, 70), np.uint8), np.ones((40, 1), np.uint8)):
        # Video compression smears outlines, which would otherwise join everything together
        runs = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        for x, y, w, h, _ in cv2.connectedComponentsWithStats(runs)[2][1:]:
            if min(w, h) <= 8 and _is_outline((x, y, w, h), boxes):
                mask[max(0, y - 2):y + h + 2, max(0, x - 2):x + w + 2] = 0

    size = (small.shape[1], small.shape[0])
    best = None
    for grouping in GROUPINGS:
        pieces = _pieces(mask, grouping)
        if not pieces or len(pieces) > 400:
            continue
        crops = [cv2.resize(image[y:y + h, x:x + w],
                            (max(1, round(w * factor)), max(1, round(h * factor))),
                            interpolation=cv2.INTER_AREA) for x, y, w, h in pieces]
        sheet = _pack(crops, background, tier)
        notes = _write_notes(background, boxes, lines, pieces, factor, size)
        cost = image_tokens(sheet.shape[1], sheet.shape[0], tier) + text_tokens(notes)
        if best is None or cost < best[0]:
            best = cost, sheet, notes, pieces, crops
    if best is None:
        return None
    cost, sheet, notes, pieces, crops = best
    rebuilt = _rebuild(size, background, boxes, lines, pieces, crops, factor)
    return CompactPicture(sheet, notes, len(pieces), cost,
                          *_compare(small, rebuilt)), rebuilt


def attempts(image: np.ndarray, small_width: int = 960, tier: str = "high"):
    """Every version that was tried, with its rebuilt screen. Useful for checking the method."""
    height, width = image.shape[:2]
    factor = min(1.0, small_width / width)
    small = image if factor == 1 else cv2.resize(
        image, (small_width, round(height * factor)), interpolation=cv2.INTER_AREA)
    colors = _flat_colors(image)
    # The most common color is not always the page behind everything, so try the runner-up too
    tried = [_attempt(image, small, colors, i, factor, tier) for i in range(min(2, len(colors)))]
    return [t for t in tried if t]


def compact(image: np.ndarray, small_width: int = 960, tier: str = "high",
            min_saving: float = 0.1) -> CompactPicture | None:
    """The packed version of a screen, or None when a normal small picture is the better choice."""
    height, width = image.shape[:2]
    factor = min(1.0, small_width / width)
    normal = image_tokens(round(width * factor), round(height * factor), tier)
    good = [picture for picture, _ in attempts(image, small_width, tier)
            if picture.wrong_area <= MAX_WRONG_AREA and picture.missing <= MAX_MISSING
            and picture.tokens <= normal * (1 - min_saving)]
    return min(good, key=lambda p: p.tokens, default=None)
