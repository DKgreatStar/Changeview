"""One movement formula for every large thing in the picture: where it is, how fast it goes, and how that
speed changes. When the camera itself moves, that comes first, and things are what moves differently from it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

import cv2
import numpy as np

WORK_WIDTH, COLOR_WIDTH = 480, 800      # how wide the pictures are for the flow, and for the colors
LEAST_AREA = 0.0012         # of the picture; smaller things are left to the color method
MOST_THINGS, MOST_TRIED = 8, 14          # things told, and looked into


@dataclass
class Move:
    """One moving thing: its middle, size, speed per second, how that changes per second, and its color.
    All in pixels of the picture."""
    x: float
    y: float
    width: int
    height: int
    right: float
    down: float
    color: str
    right_change: float = 0
    down_change: float = 0

    def resized(self, by: float) -> Move:
        return Move(self.x * by, self.y * by, round(self.width * by), round(self.height * by), self.right * by,
                    self.down * by, self.color, self.right_change * by, self.down_change * by)


@dataclass
class Camera:
    right: float            # how fast the whole picture slides
    down: float


def moving_things(looks: list[tuple[float, np.ndarray]]) -> tuple[Camera | None, list[Move]]:
    """From a few looks (seconds, picture) close together: the camera, if it moves, and up to 6 things."""
    if len(looks) < 2 or len({image.shape for _, image in looks}) > 1 or \
            any(b[0] <= a[0] for a, b in zip(looks, looks[1:])):
        return None, []
    width = looks[0][1].shape[1]
    up = max(1.0, width / COLOR_WIDTH)
    size = (round(width / up), max(16, round(looks[0][1].shape[0] / up)))
    colored = [cv2.resize(image, size, interpolation=cv2.INTER_AREA) if up > 1 else image for _, image in looks]
    grey = [shrink(image) for image in colored]

    def compare(k: int) -> tuple[Camera | None, list[Move]]:
        t0, t1 = looks[k][0], looks[k + 1][0]
        camera, things = flow_things(t0, grey[k], t1, grey[k + 1], colored[k + 1])
        if camera is None:     # still: the color method also finds small, plain and very fast things
            plain = movements(t0, colored[k], t1, colored[k + 1])
            things = plain + [t for t in things if not any(inside(t, p) or inside(p, t) for p in plain)]
        return camera and Camera(camera.right * up, camera.down * up), [t.resized(up) for t in things]

    with ThreadPoolExecutor(4) as workers:
        pairs = list(workers.map(compare, range(len(looks) - 1)))
    slides = [c for c, _ in pairs if c]
    camera = Camera(float(np.median([c.right for c in slides])), float(np.median([c.down for c in slides]))) \
        if 2 * len(slides) > len(pairs) else None
    times, found = [t - looks[-1][0] for t, _ in looks], []
    for back, (_, things) in enumerate(reversed(pairs[-2:])):        # the last pair may have missed one
        for thing in things:
            thing = thing.resized(1 / up)
            if thing.width < 0.6 * size[0] and not any(inside(thing, f) for f in found if not back):
                sure = follow(thing, colored, times, len(looks) - 1 - back)
                if sure and speed(sure, camera, up) > 4 and \
                        not any(inside(sure, f) or inside(f, sure) for f in found):
                    found.append(sure)
    found.sort(key=lambda m: -m.width * m.height)
    return camera, [m.resized(up) for m in found[:MOST_THINGS]]


def inside(a: Move, b: Move) -> bool:
    return abs(a.x - b.x) < b.width / 2 and abs(a.y - b.y) < b.height / 2


def follow(thing: Move, looks: list[np.ndarray], times: list[float], seen: int) -> Move | None:
    """Look for one thing in every look by its appearance, and fit one formula to all the places it was.
    None when it can not be recognized, because then no formula can be trusted."""
    height, width = looks[0].shape[:2]
    x, y = round(thing.x), round(thing.y)
    for part in (0.36, 0.62):                  # its inside, or its outline too when the inside is plain
        half_w, half_h = max(5, round(thing.width * part)), max(5, round(thing.height * part))
        left, top = max(0, x - half_w), max(0, y - half_h)
        sample = looks[seen][top:y + half_h, left:x + half_w]
        if sample.size and sample.std(axis=(0, 1)).max() >= 4:
            break
    if min(sample.shape[:2]) < 8 or sample.std(axis=(0, 1)).max() < 4:     # nothing to recognize it by: trust the pair
        return thing if seen == len(looks) - 1 else None
    dx, dy = thing.x - left, thing.y - top     # from the sample's corner to the thing's middle
    places = {seen: (thing.x, thing.y)}
    for order in (range(seen + 1, len(looks)), range(seen - 1, -1, -1)):
        near = seen
        for k in order:
            gap = times[k] - times[near]
            others = [n for n in places if n != near]
            v = (thing.right, thing.down)
            if others:         # the speed between the two nearest places it was seen at
                n = min(others, key=lambda n: abs(n - near))
                v = tuple((places[near][c] - places[n][c]) / (times[near] - times[n]) for c in (0, 1))
            wide = 12 + 0.5 * max(half_w, half_h) + 40 * abs(gap)
            ex, ey = places[near][0] + v[0] * gap - dx, places[near][1] + v[1] * gap - dy
            x0, y0 = int(max(0, ex - wide)), int(max(0, ey - wide))
            area = looks[k][y0:int(max(0, ey + wide)) + sample.shape[0], x0:int(max(0, ex + wide)) + sample.shape[1]]
            if area.shape[0] < sample.shape[0] or area.shape[1] < sample.shape[1]:
                continue
            score = cv2.matchTemplate(area, sample, cv2.TM_CCOEFF_NORMED)
            _, best, _, (bx, by) = cv2.minMaxLoc(score)
            if best > 0.75:
                places[k] = (x0 + bx + dx, y0 + by + dy)
                near = k
    if len(looks) - 1 not in places:
        return None
    if len(places) < 3:
        return thing if seen == len(looks) - 1 else None
    order = sorted(places)
    t, at = np.array([times[k] for k in order]), np.array([places[k] for k in order])
    line, off = fitted(t, at, 1)
    if off > 1.2 and len(t) > 3:
        curve, less = fitted(t, at, 2)
        if less < 1.2 and less < 0.5 * off:    # it falls, speeds up or slows down
            return replace(thing, x=at[-1][0], y=at[-1][1], right=curve[1][0], down=curve[1][1],
                           right_change=2 * curve[2][0], down_change=2 * curve[2][1])
        line, _ = fitted(t[-3:], at[-3:], 1)   # it bounced or turned: only what came last counts
    return replace(thing, x=at[-1][0], y=at[-1][1], right=line[1][0], down=line[1][1])


def fitted(t: np.ndarray, at: np.ndarray, power: int) -> tuple[list[list[float]], float]:
    """The best formula of that power, and how many pixels it is off."""
    grid = np.stack([t ** k for k in range(power + 1)], 1)
    parts, *_ = np.linalg.lstsq(grid, at, rcond=None)
    return parts.tolist(), float(np.sqrt(((grid @ parts - at) ** 2).sum(1).mean()))


def speed(m: Move, camera: Camera | None, up: float) -> float:
    """Of its own, apart from the camera's."""
    return abs(m.right - (camera.right / up if camera else 0)) + abs(m.down - (camera.down / up if camera else 0))


def shrink(image: np.ndarray) -> np.ndarray:
    size = (WORK_WIDTH, max(16, round(image.shape[0] * WORK_WIDTH / image.shape[1])))
    return cv2.cvtColor(cv2.resize(image, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def fit(points: np.ndarray, moved: np.ndarray) -> tuple[np.ndarray | None, float]:
    """The slide, turn and change of size that explains most of the points, and how many it explains."""
    if len(points) < 6:
        return None, 0
    formula, good = cv2.estimateAffinePartial2D(points, moved, ransacReprojThreshold=0.7, maxIters=200)
    return formula, float(good.mean()) if formula is not None else 0


def flow_things(t0: float, before: np.ndarray, t1: float, now: np.ndarray,
                full: np.ndarray) -> tuple[Camera | None, list[Move]]:
    """What moved between two small grey looks, from how every bit of the surface moved."""
    height, width = now.shape
    up, seconds = full.shape[1] / width, t1 - t0
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM).calc(now, before, None)
    rows, columns = np.mgrid[4:height:8, 4:width:8]
    points = np.stack([columns.ravel(), rows.ravel()], 1).astype(np.float32)
    # Plain areas look the same wherever they go, so only places with detail say how the camera moved
    detail = cv2.morphologyEx(now, cv2.MORPH_GRADIENT, np.ones((9, 9), np.uint8))[rows, columns].ravel() > 12
    whole, sure = None, 0.0
    if detail.mean() > 0.15:
        whole, sure = fit(points[detail], (points + flow[rows, columns].reshape(-1, 2))[detail])
    camera = None
    if whole is not None and sure > 0.3:
        x, y = whole @ np.array([width / 2, height / 2, 1])
        slide = Camera((width / 2 - x) / seconds * up, (height / 2 - y) / seconds * up)
        if abs(slide.right) + abs(slide.down) > 15 or abs(np.hypot(whole[0, 0], whole[1, 0]) - 1) > 0.01:
            camera = slide
    if camera is None:
        whole = np.float32([[1, 0, 0], [0, 1, 0]])
    across, along = np.arange(width, dtype=np.float32)[None], np.arange(height, dtype=np.float32)[:, None]
    rest = np.dstack([flow[..., 0] - (whole[0, 0] * across + whole[0, 1] * along + whole[0, 2] - across),
                      flow[..., 1] - (whole[1, 0] * across + whole[1, 1] * along + whole[1, 2] - along)])
    todo = (cv2.magnitude(rest[..., 0], rest[..., 1]) > 0.6).astype(np.uint8)
    todo = cv2.morphologyEx(todo, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    steps = np.clip(np.round(rest / 1.5) + 32, 0, 63).astype(np.int16)
    key = steps[..., 0].astype(np.int32) * 64 + steps[..., 1]
    least, found = LEAST_AREA * width * height, []
    for _ in range(16):                        # the most common movement first, then the next
        if cv2.countNonZero(todo) < least or len(found) >= MOST_TRIED:
            break
        a, b = divmod(int(np.bincount(key[todo > 0]).argmax()), 64)
        alike = cv2.inRange(steps, (a - 1, b - 1), (a + 1, b + 1)) & (todo * 255)
        todo[alike > 0] = 0
        alike = cv2.morphologyEx(alike, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        _, labels, stats, middles = cv2.connectedComponentsWithStats(alike)
        for k in (1 + np.argsort(-stats[1:, cv2.CC_STAT_AREA], kind="stable")[:MOST_TRIED]).tolist():
            x, y, w, h, area = stats[k].tolist()
            if area < max(least, 0.4 * w * h) or w * h > 0.5 * width * height or len(found) >= MOST_TRIED:
                continue
            down, right = np.nonzero(labels[y:y + h, x:x + w] == k)
            step = max(1, area // 250)
            down, right = down[::step] + y, right[::step] + x
            points = np.stack([right, down], 1).astype(np.float32)
            formula, sure = fit(points, points + flow[down, right])
            if sure < 0.5:
                continue
            px, py = middles[k]
            ox, oy = formula @ np.array([px, py, 1])
            spots = np.stack([down * up, right * up]).astype(int)
            blue, green, red = np.median(full[np.minimum(spots[0], full.shape[0] - 1),
                                              np.minimum(spots[1], full.shape[1] - 1)], axis=0).astype(int).tolist()
            found.append(Move(px * up, py * up, round(w * up), round(h * up), (px - ox) / seconds * up,
                              (py - oy) / seconds * up, f"#{red:02x}{green:02x}{blue:02x}"))
    return camera, found


def movements(t0: float, before: np.ndarray, t1: float, now: np.ndarray) -> list[Move]:
    """Up to 6 things that moved between two pictures, biggest first."""
    if before.shape != now.shape or t1 <= t0:
        return []
    changed = strongest(now, before, 30)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(changed, np.ones((9, 9), np.uint8)))
    # Of something large that moved a little, only the front and back edges change. So mark all of it
    areas = np.zeros(changed.shape, np.uint8)
    for k in 1 + np.argsort(-stats[1:, cv2.CC_STAT_AREA], kind="stable")[:12]:
        x, y, w, h = (int(v) for v in stats[k, :4])
        cv2.rectangle(areas, (x, y), (x + w - 1, y + h - 1), 255, -1)
        rows, columns = np.nonzero(changed[y:y + h, x:x + w] & (labels[y:y + h, x:x + w] == k))
        if not len(rows):
            continue
        middle = np.argmin(abs(rows - rows.mean()) + abs(columns - columns.mean()))
        seed = (x + int(columns[middle]), y + int(rows[middle]))
        for image in (before, now):
            size, _, _, (fx, fy, fw, fh) = cv2.floodFill(
                image, np.zeros((image.shape[0] + 2, image.shape[1] + 2), np.uint8), seed, 0, (12,) * 3, (12,) * 3,
                4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE)
            if fw * fh < 0.1 * areas.size:     # larger: that was the background
                cv2.rectangle(areas, (fx, fy), (fx + fw - 1, fy + fh - 1), 255, -1)
    _, _, stats, _ = cv2.connectedComponentsWithStats(areas)
    found = []
    for x, y, w, h, _ in sorted(stats[1:].tolist(), key=lambda s: -s[4])[:6]:
        left, top = max(0, x - 6), max(0, y - 6)
        area = np.s_[top:y + h + 6, left:x + w + 6]
        old, new = main_thing(before[area]), main_thing(now[area])
        # Needs the same thing in both pictures: something that appeared has no speed yet
        if not old or not new or w * h > 0.4 * now.shape[0] * now.shape[1] or \
                not 0.7 < old.width * old.height / (new.width * new.height) < 1.4:
            continue
        right, down = (new.x - old.x) / (t1 - t0), (new.y - old.y) / (t1 - t0)
        if abs(right) + abs(down) > 2:
            found.append(Move(left + new.x, top + new.y, new.width, new.height, right, down, new.color))
    return found


def main_thing(area: np.ndarray) -> Move | None:
    """The biggest thing in an area that differs from the color around the area's edge."""
    edge = np.concatenate([area[0], area[-1], area[:, 0], area[:, -1]])
    around = np.empty_like(area)
    around[:] = np.median(edge, axis=0)
    count, labels, stats, middles = cv2.connectedComponentsWithStats(strongest(area, around, 40))
    if count < 2:
        return None
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[k, cv2.CC_STAT_AREA] < 40:
        return None
    blue, green, red = (int(c) for c in np.median(area[labels == k], axis=0))
    return Move(float(middles[k][0]), float(middles[k][1]), int(stats[k, 2]), int(stats[k, 3]), 0, 0,
                f"#{red:02x}{green:02x}{blue:02x}")


def strongest(a: np.ndarray, b: np.ndarray, level: int) -> np.ndarray:
    """255 where any color differs by more than level. OpenCV is far quicker at this than NumPy."""
    blue, green, red = cv2.split(cv2.absdiff(a, b))
    return cv2.threshold(cv2.max(cv2.max(blue, green), red), level, 255, cv2.THRESH_BINARY)[1]
