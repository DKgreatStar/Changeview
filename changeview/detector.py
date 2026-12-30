"""Change detector: decides what, if anything, is worth sending for each frame.

Each frame is compared with what was last SENT, not with the frame before it,
so a slow change still adds up until it is noticed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .config import Config
from .tokens import image_tokens

Box = tuple[int, int, int, int]  # x, y, width, height in original pixels


@dataclass
class Decision:
    kind: str                     # "full", "crops", "scroll" or "none"
    boxes: list[Box] = field(default_factory=list)
    reason: str = ""
    scroll_by: int = 0            # pixels; positive = the page moved up
    scroll_area: Box | None = None


def overlap(a: Box, b: Box) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def union(a: Box, b: Box) -> Box:
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y


def cover_words(image: np.ndarray, box: Box, reach: int = 240) -> Box:
    """Grow a box so it does not cut a word or number in half.

    If $741 becomes $749 only the last digit changed, and a crop of just that digit
    would be misleading.
    """
    height, width = image.shape[:2]
    x, y, w, h = box
    left, top = max(0, x - reach), max(0, y - 40)
    right, bottom = min(width, x + w + reach), min(height, y + h + 40)
    gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
    edges = cv2.morphologyEx(gray, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    ink = cv2.threshold(edges, 40, 255, cv2.THRESH_BINARY)[1]
    ink = cv2.dilate(ink, np.ones((1, 9), np.uint8))          # joins letters, not lines
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    result = box
    for i in range(1, count):
        px, py, pw, ph = (int(v) for v in stats[i, :4])
        part = (px + left, py + top, pw, ph)
        # Words are short and mostly filled in; borders and pictures are not
        if ph <= 80 and pw <= 420 and stats[i, 4] > 0.3 * pw * ph and overlap(part, box):
            result = union(result, part)
    return result


class ChangeDetector:
    def __init__(self, config: Config):
        self.config = config
        self.reference: np.ndarray | None = None   # what the AI has effectively seen
        self.previous: np.ndarray | None = None
        self.moving_since: np.ndarray | None = None   # per 32-pixel cell
        self.last_moved: np.ndarray | None = None
        self.changes_since_full = 0
        self.last_full_t = 0.0

    # ---- helpers ---------------------------------------------------------
    def changed_mask(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        limit = self.config.pixel_threshold
        same = cv2.inRange(cv2.absdiff(a, b), (0, 0, 0), (limit, limit, limit))
        return cv2.bitwise_not(same)           # changed = any color channel is over the limit

    def find_boxes(self, mask: np.ndarray) -> list[Box]:
        """Group changed pixels into boxes, dropping specks."""
        if cv2.countNonZero(mask) < self.config.min_changed_pixels:
            return []
        size = self.config.merge_distance | 1
        joined = cv2.dilate(mask, np.ones((size, size), np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
        boxes = []
        for i in range(1, count):
            x, y, w, h = (int(v) for v in stats[i, :4])
            part = mask[y:y + h, x:x + w].copy()
            part[labels[y:y + h, x:x + w] != i] = 0
            if cv2.countNonZero(part) < self.config.min_changed_pixels:
                continue
            bx, by, bw, bh = cv2.boundingRect(part)
            boxes.append((x + bx, y + by, bw, bh))
        return boxes

    def pad(self, box: Box, width: int, height: int) -> Box:
        x, y, w, h = box
        p = self.config.crop_padding
        new_w = min(width, max(w + 2 * p, self.config.min_crop_width))
        new_h = min(height, max(h + 2 * p, self.config.min_crop_height))
        x = int(np.clip(x + w // 2 - new_w // 2, 0, width - new_w))
        y = int(np.clip(y + h // 2 - new_h // 2, 0, height - new_h))
        return x, y, new_w, new_h

    @staticmethod
    def merge_overlaps(boxes: list[Box]) -> list[Box]:
        boxes = list(boxes)
        merged = True
        while merged:
            merged = False
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    if overlap(boxes[i], boxes[j]):
                        boxes[i] = union(boxes[i], boxes[j])
                        del boxes[j]
                        merged = True
                        break
                if merged:
                    break
        return boxes

    def small_size(self, width: int, height: int) -> tuple[int, int]:
        if not self.config.use_small_picture or width <= self.config.small_width:
            return width, height
        return self.config.small_width, round(height * self.config.small_width / width)

    def _track_motion(self, image: np.ndarray, t: float) -> None:
        """Remember, per 32-pixel cell, when it last moved and when that motion began.

        Short pauses do not count as stopping, because recordings are often choppy.
        """
        h, w = image.shape[:2]
        rows, cols = -(-h // 32), -(-w // 32)
        if self.moving_since is None:
            self.moving_since = np.full((rows, cols), np.inf)
            self.last_moved = np.full((rows, cols), -np.inf)
        if self.previous is None:
            return
        active = np.zeros((rows, cols), bool)
        mask = None if image is self.previous else self.changed_mask(image, self.previous)
        if mask is not None and cv2.countNonZero(mask):
            padded = cv2.copyMakeBorder(mask, 0, rows * 32 - h, 0, cols * 32 - w, cv2.BORDER_CONSTANT)
            # Maximum per cell, so even a one-pixel change counts
            active = padded.reshape(rows, 32, cols, 32).max(axis=(1, 3)) > 0
        settled = t - self.last_moved > self.config.settle_seconds
        self.moving_since[settled] = np.inf
        self.moving_since[active & np.isinf(self.moving_since)] = t
        self.last_moved[active] = t

    def _is_held(self, box: Box, t: float) -> bool:
        """True while an area is still moving and we have not waited long enough."""
        x, y, w, h = box
        cells = self.moving_since[y // 32:(y + h - 1) // 32 + 1, x // 32:(x + w - 1) // 32 + 1]
        since = cells.min() if cells.size else np.inf
        return bool(np.isfinite(since) and t - since < self.config.max_hold_seconds)

    def find_scroll(self, image: np.ndarray, area: Box) -> int:
        """How many pixels `area` moved up since the reference, or 0 if it did not scroll."""
        x, y, w, h = area
        old = cv2.cvtColor(self.reference[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        new = cv2.cvtColor(image[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        # Only rows matter for moving up or down, so guessing is done on narrow pictures. Every guess is tested on the real ones
        narrow = max(8, w // 8), h
        slim_old, slim_new = (cv2.resize(p, narrow, interpolation=cv2.INTER_AREA) if w >= 64 else p for p in (old, new))
        strip = max(32, h // 8)
        guesses = set()
        for part in range(9):
            start = (h - strip) * part // 8
            piece = old[start:start + strip]
            if piece.shape[0] < strip or piece.std() < 6:
                continue
            scores = cv2.matchTemplate(slim_new, slim_old[start:start + strip], cv2.TM_CCOEFF_NORMED)[:, 0]
            best = int(scores.argmax())
            if scores[best] > 0.92 and 0 < abs(start - best) < h * 0.9:
                guesses.add(start - best)
        # Rows in a list look alike, so test every guess and keep the one that fits best
        limit = self.config.pixel_threshold
        before = np.count_nonzero(cv2.absdiff(old, new) > limit) / h
        best_shift, best_wrong = 0, 0.25 * before
        for shift in guesses:
            a = old[shift:] if shift > 0 else old[:shift]
            b = new[:-shift] if shift > 0 else new[-shift:]
            wrong = np.count_nonzero(cv2.absdiff(a, b) > limit) / len(a)
            if wrong < best_wrong:
                best_shift, best_wrong = shift, wrong
        return best_shift

    # ---- main entry points ----------------------------------------------
    def examine(self, image: np.ndarray, t: float, ignore: list[Box] = ()) -> Decision:
        """Decide what to send. Areas in `ignore` belong to a tracked pattern."""
        if self.reference is None or self.reference.shape != image.shape:
            self.previous = self.moving_since = None
            self._track_motion(image, t)
            self.previous = image
            return Decision("full", reason="first picture")

        self._track_motion(image, t)
        self.previous = image
        height, width = image.shape[:2]
        mask = self.changed_mask(image, self.reference)
        for x, y, w, h in ignore:
            mask[y:y + h, x:x + w] = 0

        ready = [b for b in self.find_boxes(mask) if not self._is_held(b, t)]
        if not ready:
            return self._refresh_if_stale(t) or Decision("none")

        whole = ready[0]
        for box in ready[1:]:
            whole = union(whole, box)
        area = width * height
        tier = self.config.token_tier
        picture_cost = image_tokens(*self.small_size(width, height), tier)
        if self.config.use_scroll and whole[2] > width * 0.05 and whole[3] > height * 0.25:
            shift = self.find_scroll(image, whole)
            # When most of the area is new anyway, one picture of it is easier to follow than "it moved"
            if shift and abs(shift) <= 0.6 * whole[3]:
                x, y, w, h = whole
                exposed = (x, y + h - shift, w, shift) if shift > 0 else (x, y, w, -shift)
                if image_tokens(exposed[2], exposed[3], tier) > picture_cost:
                    return Decision("full", reason="after scrolling")
                return Decision("scroll", [exposed], "page scrolled", shift, whole)

        if sum(b[2] * b[3] for b in ready) > area * self.config.big_change_fraction:
            return Decision("full", reason="most of the screen changed")
        if not self.config.use_crops:
            return Decision("full", reason="something changed")
        due = self._refresh_if_stale(t)
        if due:
            return due

        if self.config.crop_style == "context":
            boxes = [self.pad(cover_words(image, b), width, height) for b in ready]
        else:
            from .exact import exact_box, is_drawn
            boxes = []
            for b in ready:
                words = cover_words(image, b)
                tight = exact_box(image, b, words)
                # In filmed pictures a small piece without its surroundings says nothing
                boxes.append(tight if is_drawn(image, self.reference, tight) else self.pad(words, width, height))
        boxes = self.merge_overlaps(boxes)
        crop_cost = sum(image_tokens(b[2], b[3], tier) for b in boxes)
        if len(boxes) > self.config.max_crops_per_step or \
                crop_cost > picture_cost:
            return Decision("full", reason="cheaper than many crops")
        return Decision("crops", sorted(boxes, key=lambda b: (b[1], b[0])))

    def _refresh_if_stale(self, t: float) -> Decision | None:
        c = self.config
        if self.changes_since_full == 0:
            return None
        if c.refresh_every_changes and self.changes_since_full >= c.refresh_every_changes:
            return Decision("full", reason=f"fresh picture after {self.changes_since_full} changes")
        if c.refresh_every_seconds and t - self.last_full_t >= c.refresh_every_seconds:
            return Decision("full", reason="fresh picture after a while")
        return None

    def mark_sent(self, image: np.ndarray, t: float, decision: Decision) -> None:
        """Record what the AI has now seen."""
        # An area that keeps moving waits again, so it is not resent on every frame
        areas = [(0, 0, image.shape[1], image.shape[0])] if decision.kind == "full" else \
            decision.boxes + ([decision.scroll_area] if decision.scroll_area else [])
        for x, y, w, h in areas:
            cells = self.moving_since[y // 32:(y + h - 1) // 32 + 1, x // 32:(x + w - 1) // 32 + 1]
            cells[np.isfinite(cells)] = t
        if decision.kind == "full":
            self.reference = image.copy()
            self.changes_since_full, self.last_full_t = 0, t
            return
        if decision.kind == "scroll":
            # Shift the old view too. Anything else that changed while scrolling
            # still differs from the reference, so it is sent on the next frame.
            x, y, w, h = decision.scroll_area
            old = self.reference[y:y + h, x:x + w].copy()
            by = decision.scroll_by
            if by > 0:
                self.reference[y:y + h - by, x:x + w] = old[by:]
            else:
                self.reference[y - by:y + h, x:x + w] = old[:by]
        for x, y, w, h in decision.boxes:
            self.reference[y:y + h, x:x + w] = image[y:y + h, x:x + w]
        self.changes_since_full += len(decision.boxes)
