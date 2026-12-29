"""Text reader: reads on-screen words at original resolution using Tesseract."""

from __future__ import annotations

import os
import shutil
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


class TextReader:
    def __init__(self) -> None:
        self.command = find_tesseract()
        self.available = False
        if self.command:
            try:
                import pytesseract
                pytesseract.pytesseract.tesseract_cmd = self.command
                self._engine = pytesseract
                self.available = knows_english(self.command)
            except ImportError:
                pass

    def read_block(self, image: np.ndarray) -> tuple[str, float]:
        """One prepared block of dark letters on white: (text, how sure the reader is from 0 to 100)."""
        data = self._engine.image_to_data(image, config="--psm 6", output_type=self._engine.Output.DICT)
        words = [(w, float(c)) for w, c in zip(data["text"], data["conf"]) if w.strip() and float(c) >= 0]
        return " ".join(w for w, _ in words), sum(c for _, c in words) / len(words) if words else 0.0

    def read(self, image: np.ndarray, scattered: bool = False) -> list[Line]:
        """`scattered` keeps text that stands apart on one line, such as table columns, separate."""
        if not self.available or image.size == 0:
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
