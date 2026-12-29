"""Pattern tracker (on trial): turns repeating motion into short text notes.

An area counts as repeating when what it shows now keeps matching what it showed
earlier, with something different in between. Video and progress bars keep showing
new content, so they do not qualify and stay with the change detector.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from .config import Config
from .detector import Box, overlap, union


@dataclass
class Pattern:
    id: int
    box: Box
    started: float
    looks: np.ndarray                 # the set of appearances seen while repeating
    tolerance: float                  # further than this from every known look = something new
    step: float                       # smaller differences than this do not count as moving
    longest_pause: float
    last_change: float
    last_look: np.ndarray
    strange_frames: int = 0


@dataclass
class PatternEvent:
    kind: str                         # "started", "stopped" or "broke"
    pattern: Pattern
    t: float


@dataclass
class _Candidate:
    box: Box
    looks: deque = field(default_factory=deque)   # (time, small gray picture)


def _look(image: np.ndarray, box: Box) -> np.ndarray:
    x, y, w, h = box
    gray = cv2.cvtColor(image[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
    side = 40
    small = cv2.resize(gray, (min(side, w), min(side, h)), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(small, (3, 3), 0).astype(np.float32)


def _distance(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.sqrt(np.mean((a - b) ** 2)))


class PatternTracker:
    def __init__(self, config: Config):
        self.config = config
        self.recent: deque = deque()          # (time, change mask at quarter size)
        self.history: deque = deque()         # (time, frame)
        self.previous_small: np.ndarray | None = None
        self.active: list[Pattern] = []
        self.next_id = 1
        self.frames = 0

    @property
    def busy_boxes(self) -> list[Box]:
        return [p.box for p in self.active]

    def update(self, image: np.ndarray, t: float) -> list[PatternEvent]:
        self.frames += 1
        events = self._check_active(image, t)
        window = self.config.pattern_window_seconds
        small = cv2.resize(image, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
        if self.previous_small is not None and self.previous_small.shape == small.shape:
            diff = cv2.absdiff(small, self.previous_small).max(axis=2)
            self.recent.append((t, (diff > 10).astype(np.uint8)))
        else:
            self.recent.clear()
            self.history.clear()
        self.previous_small = small
        self.history.append((t, image))
        for queue in (self.recent, self.history):
            while queue and t - queue[0][0] > window:
                queue.popleft()
        events += self._look_for_new(image, t)
        return events

    def _look_for_new(self, image: np.ndarray, t: float) -> list[PatternEvent]:
        # Checking twice a second is plenty and keeps this cheap
        if len(self.recent) < 12 or self.frames % 4:
            return []
        activity = np.sum([m for _, m in self.recent], axis=0).astype(np.float32)
        hot = (activity >= self.config.pattern_min_changes).astype(np.uint8)
        if not hot.any():
            return []
        hot = cv2.dilate(hot, np.ones((7, 7), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(hot)
        height, width = image.shape[:2]
        events = []
        for i in range(1, count):
            x, y, w, h = (int(v) * 4 for v in stats[i, :4])
            box = (x, y, min(w, width - x), min(h, height - y))
            if any(overlap(box, p.box) for p in self.active):
                continue
            pattern = self._test(box, t)
            if pattern:
                self.active.append(pattern)
                events.append(PatternEvent("started", pattern, t))
        return events

    def _test(self, box: Box, t: float) -> Pattern | None:
        times = [ft for ft, _ in self.history]
        looks = [_look(f, box) for _, f in self.history]
        n = len(looks)
        table = np.array([[_distance(a, b) for b in looks] for a in looks])
        spread = float(np.percentile(table, 75))
        if spread < 2.0:
            return None
        # Half the usual difference: a spinner rarely stops at exactly the same angle twice
        same = max(0.5 * spread, 1.2)
        # Recent frames must look like an earlier one, with a different look in between
        checked = matched = 0
        for i in range(n // 2, n):
            checked += 1
            for j in range(i - 2, -1, -1):
                if table[i, j] < same and table[i, j + 1:i].max() > 1.5 * same:
                    matched += 1
                    break
        if matched < 0.85 * checked:
            return None
        changes = [times[i] for i in range(1, n) if table[i, i - 1] > 0.6 * same]
        if len(changes) < self.config.pattern_min_changes or t - changes[-1] > 1.5:
            return None
        pauses = np.diff(changes)
        return Pattern(self._new_id(), box, times[0], np.array(looks), 1.3 * same, 0.6 * same,
                       float(pauses.max()) if len(pauses) else 0.5, changes[-1], looks[-1])

    def _new_id(self) -> int:
        self.next_id += 1
        return self.next_id - 1

    def _check_active(self, image: np.ndarray, t: float) -> list[PatternEvent]:
        events = []
        for p in list(self.active):
            look = _look(image, p.box)
            nearest = float(np.sqrt(((p.looks - look) ** 2).mean(axis=(1, 2))).min())
            p.strange_frames = p.strange_frames + 1 if nearest > p.tolerance else 0
            if _distance(look, p.last_look) > p.step:
                p.last_change, p.last_look = t, look
            if p.strange_frames >= 2:
                kind = "broke"
            elif t - p.last_change > max(1.0, 1.8 * p.longest_pause):
                kind = "stopped"
            else:
                continue
            self.active.remove(p)
            self.recent.clear()
            self.history.clear()
            events.append(PatternEvent(kind, p, t))
        return events
