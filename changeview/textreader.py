"""Text reader: reads on-screen words at original resolution using Tesseract."""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("OMP_THREAD_LIMIT", "1")


@dataclass
class Line:
    text: str
    box: tuple[int, int, int, int]
    letter_height: int               # typical word height in original pixels


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found and Path(found).is_absolute():   # not one that lies in the current folder
        return found
    # Apps started from the desktop often do not know the folders a terminal knows
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    usual = [Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
             local / "Programs" / "Tesseract-OCR" / "tesseract.exe", local / "Tesseract-OCR" / "tesseract.exe",
             Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract")]
    return next((str(p) for p in usual if p.is_absolute() and p.exists()), None)


@lru_cache
def knows_english(command: str) -> bool:
    """Tesseract can be installed without any language, and then every reading fails."""
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = command
    try:
        return "eng" in pytesseract.get_languages(config="")
    except (RuntimeError, OSError):
        return False


DEGREES = re.compile(r"\b(\d+(?:\.\d+)?)0([FC])\b")        # Windows takes the sign in 77°F for a zero
# A dotted or slashed zero comes out as "@" or "Ø". Only repaired between digits of a code such as PX-4092: elsewhere both
# signs can be meant, as in an e-mail address, "2@5.99" or a diameter such as 4Ø12
CODE = re.compile(r"(?<!\S)[A-Za-z]{1,4}-\d[\d@Ø]*\d(?![^\s,;:.)\]]|\.\w)")


def zeros(text: str) -> str:
    return CODE.sub(lambda found: found.group().replace("@", "0").replace("Ø", "0"), text)


def windows_reader():
    """One for the whole program, also when several pictures ask at once, or None where Windows has no text reader."""
    with ONE_AT_A_TIME:
        return _windows_reader()


ONE_AT_A_TIME = threading.Lock()


@lru_cache
def _windows_reader():
    if sys.platform != "win32" or os.environ.get("CHANGEVIEW_READER") == "tesseract":
        return None
    from .winreader import WindowsReader
    reader = WindowsReader()
    return reader if reader.works() else None


def apart(words: list[tuple[int, int, int, int, str]]) -> list[list[tuple[int, int, int, int, str]]]:
    """Words of one line, split where the gap is so wide that they are separate things, such as table columns."""
    parts = [words[:1]]
    for before, word in zip(words, words[1:]):
        if word[0] - before[0] - before[2] > 1.5 * max(before[3], word[3]):
            parts.append([])
        parts[-1].append(word)
    return parts


BLURRY = 0.68                        # letters with hard edges measure 0.8 to 1, those in a squeezed video 0.5 to 0.6


def hardness(gray: np.ndarray, lines: list[Line]) -> float:
    """How steep the edges of the letters are, as part of their contrast. 1 when there are no words to measure."""
    steps = gray.astype(np.int16)
    steps = np.maximum(np.abs(np.diff(steps, axis=1))[:-1], np.abs(np.diff(steps, axis=0))[:, :-1])
    found = []
    for line in sorted(lines, key=lambda one: -len(one.text))[:30]:        # enough to know, and quicker than all
        x, y, w, h = (max(0, v) for v in line.box)
        area, edges = gray[y:y + h, x:x + w], steps[y:y + h, x:x + w]
        if edges.size < 40:
            continue
        dark, light = np.percentile(area, (2, 98))
        if light - dark > 40:
            found += [float(np.percentile(edges, 95) / (light - dark))] * len(line.text)
    return float(np.median(found)) if found else 1.0


class TextReader:
    def __init__(self) -> None:
        self.command = find_tesseract()
        self.tesseract = False
        self.blurry = 0                        # blurry pictures in a row: a whole video usually is, or is not
        if self.command:
            try:
                import pytesseract
                pytesseract.pytesseract.tesseract_cmd = self.command
                self._engine = pytesseract
                self.tesseract = knows_english(self.command)
            except ImportError:
                pass
        self.available = self.tesseract or windows_reader() is not None

    def read_block(self, image: np.ndarray) -> tuple[str, float]:
        """One prepared block of dark letters on white: (text, how sure the reader is from 0 to 100)."""
        data = self._engine.image_to_data(image, config="--psm 6", output_type=self._engine.Output.DICT)
        words = [(w, float(c)) for w, c in zip(data["text"], data["conf"]) if w.strip() and float(c) >= 0]
        return " ".join(w for w, _ in words), sum(c for _, c in words) / len(words) if words else 0.0

    def read(self, image: np.ndarray, scattered: bool = False) -> list[Line]:
        """`scattered` keeps text that stands apart on one line, such as table columns, separate."""
        if image.size == 0:
            return []
        windows = windows_reader()
        if self.blurry >= 3 and self.tesseract:
            self.blurry = self.blurry + 1 if self.blurry < 20 else 2      # looked at again now and then
        elif windows:
            try:
                lines = self._read_with(windows, image)
            except (RuntimeError, OSError):
                if not self.tesseract:
                    raise                      # one picture it cannot read can still be read by Tesseract
            else:
                # Windows is as good and five times as quick, except with the blurry letters of a squeezed video
                if not self.tesseract or hardness(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), lines) >= BLURRY:
                    self.blurry = 0
                    return lines
                self.blurry += 1
        if not self.tesseract:
            return []
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if gray.mean() < 110:
            gray = 255 - gray            # Tesseract prefers dark text on light
        scale = 2 if gray.shape[0] < 700 else 1.5
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        gray = cv2.copyMakeBorder(gray, 12, 12, 12, 12, cv2.BORDER_REPLICATE)
        mode = "--psm 6" if image.shape[0] < 200 and not scattered else "--psm 11"
        data = self._engine.image_to_data(gray, config=mode, output_type=self._engine.Output.DICT)
        groups: dict[tuple, list[int]] = {}
        for i, word in enumerate(data["text"]):
            if word.strip() and float(data["conf"][i]) >= 50:
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                groups.setdefault(key, []).append(i)
        lines = []
        for ids in groups.values():
            left = min(data["left"][i] for i in ids)
            top = min(data["top"][i] for i in ids)
            right = max(data["left"][i] + data["width"][i] for i in ids)
            bottom = max(data["top"][i] + data["height"][i] for i in ids)
            heights = sorted(data["height"][i] for i in ids)
            box = tuple(round((v - 12) / scale) for v in (left, top)) + \
                tuple(round(v / scale) for v in (right - left, bottom - top))
            lines.append(Line(" ".join(data["text"][i] for i in ids), box,
                              round(heights[len(heights) // 2] / scale)))
        return lines

    def _read_with(self, windows, image: np.ndarray) -> list[Line]:
        from .winreader import LARGEST
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        scale = min(2, LARGEST / max(gray.shape))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        gray = cv2.copyMakeBorder(gray, 24, 24, 24, 24, cv2.BORDER_REPLICATE)
        lines = []
        for line in windows.read(gray):
            for words in apart(line):
                left, top = min(w[0] for w in words), min(w[1] for w in words)
                right, bottom = max(w[0] + w[2] for w in words), max(w[1] + w[3] for w in words)
                heights = sorted(w[3] for w in words)
                lines.append(Line(zeros(DEGREES.sub(r"\1°\2", " ".join(w[4] for w in words))),
                                  (round((left - 24) / scale), round((top - 24) / scale),
                                   round((right - left) / scale), round((bottom - top) / scale)),
                                  round(heights[len(heights) // 2] / scale)))
        return lines
