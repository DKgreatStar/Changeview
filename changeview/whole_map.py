"""One picture of a whole map or drawing that is larger than its window.

ChangeView drags the map along, measures how far each view really moved and joins the views. The AI then points at a place in the
overview, and ChangeView finds its way there by itself. The measuring is done by OpenCV (open source, Apache 2.0).
"""

from __future__ import annotations

import time

import cv2
import numpy as np

from .browser import BrowserProblem
from .tokens import image_tokens

PART, MOST_VIEWS, MOST_SECONDS = 0.72, 60, 30.0        # of the window for each drag; apps give up on slow tools
LONGEST_EDGE, MOST_TOKENS = 1540, 1560

FRAME = r"""((x, y) => {
  let e = document.elementFromPoint(x, y), last = null;
  for (; e && e !== document.body && e !== document.documentElement; e = e.parentElement) { const r = e.getBoundingClientRect(), big = r.width >= 200 && r.height >= 150;
    if (big && (['CANVAS', 'IFRAME'].includes(e.tagName.toUpperCase()) || /hidden|clip/.test(getComputedStyle(e).overflowX))) { last = e; break; } if (big && ['svg', 'IMG'].includes(e.tagName.toUpperCase()) && !last) last = e; }
  if (!last) return null;
  const whole = last.getBoundingClientRect();        // a large drawing that slides behind a smaller window: the window is what stays in place
  for (let p = last.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) { const r = p.getBoundingClientRect();
    if (/hidden|clip/.test(getComputedStyle(p).overflowX) && r.width >= 200 && r.height >= 150 && (r.width < whole.width - 4 || r.height < whole.height - 4)) { last = p; break; } }
  const all = [...document.getElementsByTagName(last.tagName.toUpperCase())]; return {tag: last.tagName.toUpperCase(), index: all.indexOf(last)};
})"""
RECT = r"""((tag, index) => { const e = document.getElementsByTagName(tag)[index]; if (!e) return null; let r = e.getBoundingClientRect();
  if (r.top < 0 || r.bottom > innerHeight) { e.scrollIntoView({block: r.height > innerHeight ? 'start' : 'center', behavior: 'instant'}); r = e.getBoundingClientRect(); }
  const x = Math.max(0, r.left), y = Math.max(0, r.top); return [x + 2, y + 2, Math.min(innerWidth, r.right) - x - 4, Math.min(innerHeight, r.bottom) - y - 4]; })"""


def gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def same(a: np.ndarray, b: np.ndarray, most: float = 0.002) -> bool:
    return a.shape == b.shape and float((cv2.absdiff(a, b) > 40).mean()) < most


def fits(before: np.ndarray, now: np.ndarray, dx: int, dy: int) -> float:
    """The share of the overlap that does not fit when the old view is moved by this much."""
    h, w = now.shape
    old = before[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)]
    new = now[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)]
    return float((cv2.absdiff(old, new) > 40).mean())


def moved(before: np.ndarray, now: np.ndarray, expected: tuple[int, int]) -> tuple[int, int] | None:
    """How far the drawing slid between two gray views, or None if that cannot be told. A few things may stay in place."""
    if same(before, now):
        return 0, 0
    h, w = now.shape
    dx, dy = expected
    if (dx or dy) and fits(before, now, dx, dy) < 0.003 and now.std() > 4:      # nearly always. Saves the search below
        return expected
    small = [cv2.resize(g, (w // 2, h // 2), interpolation=cv2.INTER_AREA) for g in (before, now)]       # sixteen times less work
    sh, sw = small[1].shape
    ph, pw, rough = sh // 4, sw // 4, set()
    for y in (0, (sh - ph) // 2, sh - ph):
        for x in (0, (sw - pw) // 2, sw - pw):
            patch = small[1][y:y + ph, x:x + pw]
            if patch.std() < 4:
                continue
            _, score, _, at = cv2.minMaxLoc(cv2.matchTemplate(small[0], patch, cv2.TM_CCOEFF_NORMED))
            if score > 0.88:
                rough.add((2 * (x - at[0]), 2 * (y - at[1])))
    found = {expected} | {(dx + i, dy + j) for dx, dy in rough for i in (-1, 0, 1) for j in (-1, 0, 1)}
    best = None
    for dx, dy in found:
        if abs(dx) > 0.9 * w or abs(dy) > 0.9 * h or not (dx or dy):
            continue
        off = fits(before, now, dx, dy)
        if off < 0.03 and (best is None or off < best[0]):
            best = (off, (dx, dy))
    return best and best[1]


class Overview:
    def __init__(self, hands, x: float, y: float):
        self.frame = hands.link._run(f"{FRAME}({x!r}, {y!r})")
        if not self.frame:
            raise BrowserProblem("there is no map or drawing at that place")
        self.whole, self.scale, self.edges, self.edges_sure = None, 1.0, True, True
        self.calm, self.late, self.ready = 0, 0, False
        self.join(hands)

    # ---- the window on the page ---------------------------------------
    def window(self, hands, quick: bool = False) -> tuple[list[float], np.ndarray]:
        """Where the drawing is on the page, and a calm picture of it. `quick`: just the first picture."""
        rect = hands.link._run(f"{RECT}({self.frame['tag']!r}, {int(self.frame['index'])})")
        if not rect or rect[2] < 100 or rect[3] < 80:
            raise BrowserProblem("the map is no longer on the page")
        last, until = None, time.monotonic() + 1.5
        while True:
            image, k = hands.link.picture(), hands.zoom
            view = image[round(rect[1] * k):round((rect[1] + rect[3]) * k), round(rect[0] * k):round((rect[0] + rect[2]) * k)]
            if quick or (last is not None and same(gray(last), gray(view), 0.0005)) or time.monotonic() > until:
                return rect, view
            last = view
            hands.link.listen(0.04)

    def drag(self, hands, rect, dx: float, dy: float) -> None:
        """Pull the drawing by this many page pixels, and hold still before letting go, so that it does not glide on."""
        x, y = round(rect[0] + rect[2] / 2 - dx / 2), round(rect[1] + rect[3] / 2 - dy / 2)
        hands._mouse("mouseMoved", x, y)
        hands._mouse("mousePressed", x, y, button="left", buttons=1, clickCount=1)
        for part in (0.1, 0.5, 1, 1):
            hands._mouse("mouseMoved", round(x + dx * part), round(y + dy * part), button="left", buttons=1)
        hands.link.listen(0.08)
        hands._mouse("mouseReleased", x + dx, y + dy, button="left", clickCount=1)

    # ---- making it ----------------------------------------------------
    def join(self, hands) -> None:
        began, k = time.monotonic(), hands.zoom
        rect, view = self.window(hands)
        at, views = [0, 0], [((0, 0), view)]

        def go(right: int, down: int) -> bool:
            """One drag. False when the edge was reached."""
            nonlocal rect, view
            if len(views) >= MOST_VIEWS or time.monotonic() - began > MOST_SECONDS:
                self.edges = False
                return False
            dx, dy = round(-right * rect[2] * PART), round(-down * rect[3] * PART)      # whole pixels, or every edge gets blurred anew
            self.drag(hands, rect, dx, dy)
            expected = (round(dx * k), round(dy * k))
            rect, now = self.window(hands, True)
            step = moved(gray(view), gray(now), expected) if view.shape == now.shape else None
            if step != expected or not self.ready:     # an edge, or a map that may still be loading: look until it is calm
                early = now
                rect, now = self.window(hands)
                self.late = max(self.late, 0 if same(gray(early), gray(now), 0.0005) else 1)
                self.calm += 1
                self.ready = self.calm >= 4 and not self.late      # four views in a row were complete at once
                step = moved(gray(view), gray(now), expected) if view.shape == now.shape else None
            if step is None:
                raise BrowserProblem("the drawing does not simply slide when it is dragged, so no overview could be made. It may have changed")
            view = now
            if step == (0, 0):
                if gray(now).std() < 2:            # an empty stretch looks the same as an edge
                    self.edges_sure = False
                return False
            at[0], at[1] = at[0] - step[0], at[1] - step[1]
            views.append((tuple(at), view))
            wanted = abs(dx * k) if right else abs(dy * k)
            return abs(step[0] if right else step[1]) > 0.9 * wanted        # shorter than the drag: that was the edge
        while go(-1, 0): pass
        while go(0, -1): pass
        way = 1
        while self.edges:
            while go(way, 0): pass
            way = -way
            before = at[1]
            more = go(0, 1)
            if at[1] == before:
                break
            if not more:                       # the last row
                while go(way, 0): pass
                break
        if len(views) == 1:
            raise BrowserProblem("dragging does not visibly move this drawing, so there is nothing to join")
        h, w = view.shape[:2]
        left, top = min(p[0] for p, _ in views), min(p[1] for p, _ in views)
        self.whole = np.full((max(p[1] for p, _ in views) - top + h, max(p[0] for p, _ in views) - left + w, 3), 128, np.uint8)
        for (x, y), v in views:
            self.whole[y - top:y - top + h, x - left:x - left + w] = v
        # Buttons and legends lying on the map stay in place while it slides. Paint over them wherever another view shows the map itself
        small = np.stack([gray(v) for _, v in views])
        middle = np.median(small[:15], axis=0).astype(np.uint8)
        still = np.mean([cv2.absdiff(g, middle) < 12 for g in small], axis=0) > 0.85
        self.free = ~cv2.dilate(still.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        if self.free.mean() > 0.4:
            for (x, y), v in views:
                self.whole[y - top:y - top + h, x - left:x - left + w][self.free] = v[self.free]
        else:                                  # a mostly empty map looks still everywhere
            self.free[:] = True
        self.views, self.size = len(views), (w, h)
        H, W = self.whole.shape[:2]
        self.scale = max(1.0, max(H, W) / LONGEST_EDGE)
        while image_tokens(round(W / self.scale), round(H / self.scale)) > MOST_TOKENS:
            self.scale *= 1.02
        self.gray = gray(self.whole)
        self.half = cv2.resize(self.gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)

    def small(self) -> np.ndarray:
        return cv2.resize(self.whole, (round(self.whole.shape[1] / self.scale), round(self.whole.shape[0] / self.scale)), interpolation=cv2.INTER_AREA)

    # ---- using it -----------------------------------------------------
    def settle(self, g: np.ndarray, x: int, y: int, reach: int) -> tuple[float, int, int] | None:
        """The best exact place near a guessed one, judged on every third pixel."""
        H, W = self.gray.shape
        spots = [(a, b) for a in range(max(0, x - reach), min(W - g.shape[1], x + reach) + 1) for b in range(max(0, y - reach), min(H - g.shape[0], y + reach) + 1)]
        thin = g[::3, ::3]
        return min(((float((cv2.absdiff(self.gray[b:b + g.shape[0]:3, a:a + g.shape[1]:3], thin) > 40).mean()), a, b) for a, b in spots), default=None)

    def locate(self, view: np.ndarray, guess: tuple[int, int] | None = None) -> tuple[int, int] | None:
        """Which part of the whole this view is. Judged by quarters, so a pop-up on the map does not matter."""
        if guess is not None:                      # after a drag it is nearly always where it was pulled to
            near = self.settle(gray(view), *guess, 1)
            if near and near[0] < 0.03 and view.std() > 6:
                return near[1], near[2]
        half = cv2.resize(gray(view), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        h, w = half.shape
        found = []
        for y in (0, h // 2):
            for x in (0, w // 2):
                patch = half[y:y + h // 2, x:x + w // 2]
                if patch.shape[0] > self.half.shape[0] or patch.shape[1] > self.half.shape[1] or patch.std() < 3:
                    continue
                _, score, _, at = cv2.minMaxLoc(cv2.matchTemplate(self.half, patch, cv2.TM_CCOEFF_NORMED))
                if score > 0.9:
                    found.append((score, 2 * (at[0] - x), 2 * (at[1] - y)))
        if not found:
            return None
        # A quarter with little on it can match in the wrong place, so every answer is checked against the whole view
        best = min(filter(None, (self.settle(gray(view), x, y, 2) for x, y in {f[1:] for f in found})), default=None)
        return (best[1], best[2]) if best and best[0] < 0.4 else None

    def bring(self, hands, x: float, y: float) -> tuple[float, float]:
        """Move the map until this place of the overview is well inside the window. Gives its position on the page."""
        tx, ty, k = x * self.scale, y * self.scale, hands.zoom
        if not (0 <= tx < self.whole.shape[1] and 0 <= ty < self.whole.shape[0]):
            raise BrowserProblem("that place is outside the overview")
        last = guess = None
        for _ in range(40):
            rect, view = self.window(hands)
            at = self.locate(view, guess)
            if at is None:
                raise BrowserProblem("the map no longer looks like its overview. Make a new overview")
            h, w = view.shape[:2]
            inx, iny = tx - at[0], ty - at[1]
            well = 0.12 * w < inx < 0.88 * w and 0.15 * h < iny < 0.85 * h
            if well or (at == last and 0 <= inx < w and 0 <= iny < h):
                return rect[0] + inx / k, rect[1] + iny / k
            if at == last:
                raise BrowserProblem("the map does not move any further towards that place")
            last = at
            most = (0.7 * rect[2], 0.7 * rect[3])
            pull = [round(max(-m, min(m, d / k))) for d, m in zip((w / 2 - inx, h / 2 - iny), most)]
            H, W = self.gray.shape
            guess = (min(W - w, max(0, round(at[0] - pull[0] * k))), min(H - h, max(0, round(at[1] - pull[1] * k))))
            self.drag(hands, rect, *pull)
        raise BrowserProblem("that place could not be reached")

    def known(self, view: np.ndarray) -> tuple[list[int], list[int] | None] | None:
        """For a view that is part of the overview: which part, in overview pixels, and the box in the view that looks different now."""
        at = self.locate(view)
        if at is None:
            return None
        h, w = view.shape[:2]
        off = (cv2.absdiff(gray(self.whole[at[1]:at[1] + h, at[0]:at[0] + w]), gray(view)) > 40).astype(np.uint8)
        off = cv2.morphologyEx(off, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        part = [round(v / self.scale) for v in (at[0], at[1], w, h)]
        if cv2.countNonZero(off) < 40:
            return part, None
        x, y, bw, bh = cv2.boundingRect(off)
        return part, [x, y, bw, bh]
