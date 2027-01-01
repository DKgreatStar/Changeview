"""Runs a video through every enabled part and saves the result as a session folder."""

from __future__ import annotations

import json
import re
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import cv2
import numpy as np

from .backup import BackupStore, clock
from .compact import compact
from .config import Config
from . import exact
from .detector import Box, ChangeDetector
from .frames import Frame, open_source, write_image
from .patterns import PatternTracker
from .textreader import Line, TextReader
from .tokens import image_tokens, text_tokens


@dataclass
class Event:
    """One thing the AI is told about: a picture, a crop, or a note."""
    mark: int                          # the number in [IMG n]
    t: float
    kind: str                          # full, crop, scroll or pattern
    note: str
    box: list[int] | None = None       # original pixels
    image: str | None = None           # file name inside the session
    size: list[int] | None = None      # width, height as sent
    tokens: int = 0
    words: str = ""                    # text read at original resolution
    group: int = 0                     # crops taken from the same frame share this
    layout: str = ""                   # for a packed picture: where each piece belongs
    placed: bool = False             # the note already says where it is


@dataclass
class Session:
    folder: Path
    config: Config
    width: int = 0
    height: int = 0
    duration: float = 0.0
    frames_examined: int = 0
    source: str = ""
    warnings: list[str] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    complete: bool = True            # False while a long recording can be read, but is still being made

    @property
    def scale(self) -> float:
        """Original pixels per small-picture pixel."""
        if not self.config.use_small_picture or self.width <= self.config.small_width:
            return 1.0
        return self.width / self.config.small_width

    def save(self) -> None:
        data = asdict(self)
        data["folder"] = ""
        fresh = self.folder / "session.new"              # swapped in whole, because others may be reading it
        fresh.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(fresh, self.folder / "session.json")

    @classmethod
    def load(cls, folder: str | Path) -> "Session":
        folder = Path(folder)
        path = folder / "session.json"
        if not path.exists():
            raise FileNotFoundError(f"{folder} is not a session folder. Run 'process' first.")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["config"] = Config(**data["config"])
        data["events"] = [Event(**e) for e in data["events"]]
        for e in data["events"]:               # a folder from someone else must not name files elsewhere
            if not isinstance(e.mark, int) or e.image and not re.fullmatch(r"IMG_\d+\.png", str(e.image)):
                raise ValueError(f"{path} was not written by ChangeView, so it is not opened.")
        data["folder"] = folder
        return cls(**data)

    def token_comparison(self) -> dict[str, int]:
        """Image tokens for this session next to simpler ways of sending the video."""
        tier = self.config.token_tier
        seconds = int(self.duration) + 1
        half = (960, max(1, round(self.height * 960 / max(1, self.width))))
        half = half if self.width > 960 else (self.width, self.height)
        return {
            "Every second, original size": seconds * image_tokens(self.width, self.height, tier),
            "Every second, 960 wide": seconds * image_tokens(*half, tier),
            "ChangeView": sum(e.tokens + text_tokens(describe(e, self)) for e in self.events),
        }


def to_small(box: Iterable[float], scale: float) -> list[int]:
    return [round(v / scale) for v in box]


def describe(event: Event, session: Session, layout: bool = True) -> str:
    """The text that goes with an event. Positions are in small-picture pixels.

    `layout` can be left out when the picture itself is not sent.
    """
    text = f"[IMG {event.mark}, {clock(event.t)}] {event.note}"
    if event.layout and layout:
        text += f". {event.layout}"
    if event.box and event.kind != "full" and not event.placed:
        x, y, w, h = to_small(event.box, session.scale)
        text += f" at x={x}, y={y}, width={w}, height={h}"
    if event.words:
        text += f". Text read at full resolution: {event.words}"
    return text


def list_words(parts: list[str], limit: int = 1200) -> str:
    """Join whole items up to a limit, and say so when some are left out."""
    kept, size = [], 0
    for part in parts:
        size += len(part) + 2
        if size > limit:
            return "; ".join(kept + [f"({len(parts) - len(kept)} more not listed, so read those from the picture)"])
        kept.append(part)
    return "; ".join(kept)


def name_rows(lines: list[Line], left: list[Line]) -> str:
    """The text of a crop, with what stands further left on the same line of the screen.

    A crop that only says "Urgent" does not tell which row of a table it belongs to.
    `lines` are in the crop, and `left` holds the text of the same height to the left of it.
    """
    parts = []
    for line in lines:
        middle = line.box[1] + line.box[3] / 2
        beside = sorted((s for s in left if any(c.isalnum() for c in s.text)
                         and abs(s.box[1] + s.box[3] / 2 - middle) <= max(6, 0.6 * line.letter_height)),
                        key=lambda s: s.box[0])
        if len(beside) > 4:
            beside = beside[:2] + beside[-2:]      # the first columns usually name the row
        if beside and sum(c.isalnum() for c in line.text) > 1:
            parts.append(f"{line.text} (further left on the same line: {', '.join(s.text[:40] for s in beside)})")
        else:
            parts.append(line.text)
    return " / ".join(parts)[:700]


class Pipeline:
    def __init__(self, folder: str | Path, config: Config | None = None):
        self.config = config or Config()
        self.config.check()
        self.folder = Path(folder)
        if (self.folder / "session.json").exists():
            raise FileExistsError(f"{self.folder} already holds a session. Choose a new folder.")
        (self.folder / "images").mkdir(parents=True, exist_ok=True)
        self.session = Session(self.folder, self.config)
        self.detector = ChangeDetector(self.config)
        self.patterns = PatternTracker(self.config) if self.config.use_patterns else None
        self.backup = BackupStore(self.folder / "backup") if self.config.use_backup else None
        self.reader = TextReader()
        self.can_read = self.reader.available and self.config.use_text_reader
        if self.config.use_text_reader and not self.reader.available:
            self.session.warnings.append(
                "Text reader is off because neither the one in Windows nor Tesseract with its English language data was found, so "
                "small text is not read and text search in the backup will not work.")
        self.pool = ThreadPoolExecutor()
        self.first = ThreadPoolExecutor(1)       # for looks someone is waiting for
        self.read_first = False
        # Each waiting picture takes memory, so the video waits when reading falls behind
        self.slots = threading.Semaphore(4 * (os.cpu_count() or 1))
        self.reading: list = []          # (event or time, future)
        self.group = 0
        self._next_text = self._next_thumb = 0.0
        self._last_read: np.ndarray | None = None
        self._unread = 0

    def _read_with_row(self, crop: np.ndarray, left: np.ndarray) -> tuple[list[Line], list[Line]]:
        lines = self.reader.read(crop)
        # Many crops only show the mouse pointer, so the rest is read only when there is text
        named = any(sum(c.isalnum() for c in line.text) > 1 for line in lines)
        return lines, self.reader.read(left, scattered=True) if named else []

    def _read(self, target, image: np.ndarray, left: np.ndarray | None = None) -> None:
        if self.read_first:
            self.reading.append((target, self.first.submit(self.reader.read, image)))
            return
        self.slots.acquire()
        job = self.pool.submit(self.reader.read, image) if left is None else \
            self.pool.submit(self._read_with_row, image, left)
        job.add_done_callback(lambda _: self.slots.release())
        self.reading.append((target, job))

    # ---- making events ---------------------------------------------------
    def _add(self, t: float, kind: str, note: str, image: np.ndarray | None,
             box: Box | None = None, sharp: np.ndarray | None = None, layout: str = "") -> Event:
        event = Event(len(self.session.events) + 1, round(t, 3), kind, note,
                      [int(v) for v in box] if box else None, group=self.group, layout=layout)
        if image is not None:
            event.image = f"IMG_{event.mark:04d}.png"
            write_image(self.folder / "images" / event.image, image)
            event.size = [image.shape[1], image.shape[0]]
            event.tokens = image_tokens(*event.size, self.config.token_tier)
        self.session.events.append(event)
        if self.can_read and sharp is not None:
            self._read(event, sharp.copy())
        return event

    def _send_full(self, frame: Frame, reason: str) -> None:
        width, height = self.detector.small_size(self.session.width, self.session.height)
        small = frame.image if width == self.session.width else \
            cv2.resize(frame.image, (width, height), interpolation=cv2.INTER_AREA)
        packed = compact(frame.image, width, self.config.token_tier) if self.config.use_compact else None
        if packed:
            small = packed.image
        self._add(frame.t, "full", f"Whole screen ({reason})", small, sharp=frame.image,
                  layout=packed.notes if packed else "")

    def _send_crop(self, frame: Frame, box: Box, note: str, kind: str = "crop") -> None:
        x, y, w, h = box
        crop = frame.image[y:y + h, x:x + w]
        if self.can_read and kind == "crop" and x > 60 and w < self.session.width / 2:
            # Read everything to the left as well, so the text can say which row this is
            event = self._add(frame.t, kind, note, crop, box)
            self._read(event, crop.copy(), frame.image[y:y + h, :x].copy())
        else:
            self._add(frame.t, kind, note, crop, box, sharp=crop)

    def _send_exact(self, frame: Frame, boxes: list[Box]) -> None:
        """Only what changed (on trial). The place is given as the middle, in small-picture pixels."""
        style, usual, left = self.config.crop_style, 1 / self.session.scale, []
        place = lambda b: f"x={round((b[0] + b[2] / 2) * usual)} y={round((b[1] + b[3] / 2) * usual)}"
        for box in boxes:
            x, y, w, h = box
            crop, before = (im[y:y + h, x:x + w] for im in (frame.image, self.detector.reference))
            if exact.emptied(crop, before):           # a few words say it, a picture of nothing costs more
                self._add(frame.t, "crop", f"Now at {place(box)}: gone, now empty", None, box)
                self.session.events[-1].placed = True
                continue
            if style == "text":
                now, sure = exact.words_of(self.reader, crop)
                was, sure_before = exact.words_of(self.reader, before)
                blank = float(before.std()) < 4
                if sure >= exact.SURE and now and (blank or sure_before >= exact.SURE and was != now):
                    self._add(frame.t, "crop", f'Now at {place(box)}: "{now}"' + ("" if blank else f' (was "{was}")'), None, box)
                    self.session.events[-1].placed = True
                    continue
            left.append((box, crop if style == "tight" else exact.resized(crop, exact.shrink_to(crop, usual))))
        if style in ("pieces", "text") and len(left) > 1:
            sheet = exact.sheet_of([crop for _, crop in left])
            self._add(frame.t, "crop", f"{len(left)} places changed. In reading order, their middles: "
                      + "; ".join(place(b) for b, _ in left), sheet)
            return
        for box, crop in left:
            event = self._add(frame.t, "crop", f"Now at {place(box)}", crop, box)
            event.placed = True
            if self.can_read and style != "text":         # the words are read as before, with the row they belong to
                x, y, w, h = box
                left_side = frame.image[y:y + h, :x].copy() if x > 60 and w < self.session.width / 2 else None
                self._read(event, frame.image[y:y + h, x:x + w].copy(), left_side)

    # ---- main loop -------------------------------------------------------
    def keep(self, frame: Frame, follows: bool = True) -> None:
        """Only file this look for searching and the overview, without preparing pictures of changes.

        `follows` is False when the look before it was not the one just before it in time."""
        if not follows:
            self._last_read = None
        s = self.session
        if not s.width:
            s.height, s.width = frame.image.shape[:2]
        s.frames_examined += 1
        s.duration = frame.t
        if self.backup:
            self._index(frame)

    def step(self, frame: Frame) -> None:
        s = self.session
        if not s.width:
            s.height, s.width = frame.image.shape[:2]
        elif frame.image.shape[:2] != (s.height, s.width):
            frame = Frame(frame.t, cv2.resize(frame.image, (s.width, s.height)))
        s.frames_examined += 1
        s.duration = frame.t
        self.last_frame = frame
        self.group += 1

        if self.patterns:
            for event in self.patterns.update(frame.image, frame.t):
                where = f"Repeating motion {event.pattern.id}"
                box = self.detector.pad(event.pattern.box, s.width, s.height)
                if event.kind == "started":
                    note = f"{where} started around {clock(event.pattern.started)}. " \
                           "It is not sent again until it stops or changes"
                elif event.kind == "stopped":
                    note = f"{where} stopped after {event.t - event.pattern.started:.0f}s. Now shows this"
                else:
                    note = f"{where} was interrupted by something new"
                if self.detector.reference is not None:
                    self._send_crop(frame, box, note, "pattern")
                    x, y, w, h = box
                    self.detector.reference[y:y + h, x:x + w] = frame.image[y:y + h, x:x + w]

        # Hide only the moving area itself, so real changes right beside it are still noticed
        busy = [(max(0, x - 8), max(0, y - 8), w + 16, h + 16)
                for x, y, w, h in self.patterns.busy_boxes] if self.patterns else []
        decision = self.detector.examine(frame.image, frame.t, busy)
        if decision.kind == "full":
            self._send_full(frame, decision.reason)
        elif decision.kind == "crops":
            if self.config.crop_style == "context":
                for box in decision.boxes:
                    self._send_crop(frame, box, "This area now looks like this")
            else:
                self._send_exact(frame, decision.boxes)
        elif decision.kind == "scroll":
            way = "up" if decision.scroll_by > 0 else "down"
            x, y, w, h = to_small(decision.scroll_area, s.scale)
            note = (f"Content inside x={x}, y={y}, width={w}, height={h} moved {way} by "
                    f"{round(abs(decision.scroll_by) / s.scale)} pixels. Newly visible part")
            self._send_crop(frame, decision.boxes[0], note, "scroll")
        if decision.kind != "none":
            self.detector.mark_sent(frame.image, frame.t, decision)
        if self.backup:
            self._index(frame)

    def _index(self, frame: Frame) -> None:
        """Regular entries that do not depend on the change detector."""
        if not self.config.thumbnail_seconds or frame.t >= self._next_thumb:
            self.backup.add_thumbnail(frame.t, frame.image)
            self._next_thumb = frame.t + self.config.thumbnail_seconds
        if self.can_read and (not self.config.index_text_seconds or frame.t >= self._next_text):
            self._next_text = frame.t + self.config.index_text_seconds
            if self._last_read is None or \
                    cv2.countNonZero(self.detector.changed_mask(frame.image, self._last_read)) > 0:
                self._last_read = frame.image
                self._read(frame.t, frame.image)

    def _send_what_was_waiting(self) -> None:
        """The recording can end while an area was still settling. Send that last state."""
        hold, self.config.max_hold_seconds = self.config.max_hold_seconds, 0
        backup, self.backup = self.backup, None
        for _ in range(2):                 # a scroll can leave one more change behind it
            self.step(self.last_frame)
        self.session.frames_examined -= 2
        self.config.max_hold_seconds, self.backup = hold, backup
        if self.config.closing_picture and self.detector.changes_since_full:
            # Without this, the final state must be pieced together from the last crops
            self.group += 1
            self._send_full(self.last_frame, "how it looks at the end")
            self.detector.changes_since_full = 0

    def publish(self) -> None:
        """Let others read what there is so far, while more looks are still being added."""
        waiting = []
        for target, job in self.reading:
            if isinstance(target, Event) or not job.done():
                waiting.append((target, job))
                continue
            try:
                for line in job.result():
                    self.backup.add(target, "screen text", line.text, line.box)
            except (RuntimeError, OSError):
                self._unread += 1
        self.reading = waiting
        self.backup.db.commit()
        self.session.complete = False
        try:
            self.session.save()
        except PermissionError:                # Windows: being read at this very moment. The next one will do
            pass

    def finish(self) -> Session:
        self.session.complete = True
        if self.session.events:
            self._send_what_was_waiting()
        limit = 9 * self.session.scale        # shorter letters are hard to read when shrunk
        failed = self._unread
        for target, job in self.reading:
            try:
                lines = job.result()
            except (RuntimeError, OSError):        # one unreadable picture must not lose the rest
                failed += 1
                continue
            if isinstance(target, Event):
                if target.kind == "full":
                    # Only repeat words that the small picture probably cannot show clearly
                    parts = []
                    for line in lines:
                        if self.session.scale > 1 and line.letter_height < limit:
                            x, y = to_small(line.box[:2], self.session.scale)
                            parts.append(f'"{line.text}" (x={x}, y={y})')
                    target.words = list_words(parts)
                else:
                    beside: list[Line] = []
                    if isinstance(lines, tuple):
                        lines, beside = lines
                    target.words = name_rows(lines, beside)
            elif self.backup:
                for line in lines:
                    self.backup.add(target, "screen text", line.text, line.box)
        self.pool.shutdown()
        self.first.shutdown()
        if failed:
            self.session.warnings.append(f"The text in {failed} of {len(self.reading)} pictures could not be read.")
        if self.backup:
            for event in self.session.events:
                self.backup.add(event.t, event.kind, f"{event.note} {event.words}".strip(),
                                event.box, event.mark)
            self.backup.close()
        self.session.save()
        return self.session

    def abandon(self) -> None:
        """Stop early and let go of every file, because Windows cannot delete files in use."""
        self.pool.shutdown(cancel_futures=True)
        self.first.shutdown(cancel_futures=True)
        if self.backup:
            self.backup.discard()


def process(source: str | Path, folder: str | Path, config: Config | None = None,
            transcript: str | Path | None = None,
            on_progress: Callable[[float], None] | None = None) -> Session:
    """Turn a recording into a session. `on_progress` is called with the time reached, in seconds."""
    config = config or Config()
    frames = open_source(source, config.analysis_fps)
    pipeline = Pipeline(folder, config)
    pipeline.session.source = Path(source).name
    if Path(source).is_dir():
        config.max_hold_seconds = 0       # separate screenshots have nothing to settle
    try:
        if pipeline.backup:
            pipeline.backup.keep_original(Path(source))
            if transcript:
                pipeline.backup.add_transcript(Path(transcript))
        for frame in frames:
            pipeline.step(frame)
            if on_progress:
                on_progress(frame.t)
        if not pipeline.session.frames_examined:
            raise ValueError(f"No frames could be read from {source}")
        return pipeline.finish()
    except BaseException:
        pipeline.abandon()
        raise
