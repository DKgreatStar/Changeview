"""The text reader that is part of Windows, and when Tesseract is used instead."""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest

from changeview import textreader, winreader
from changeview.textreader import Line, TextReader, apart, hardness

here = pytest.mark.skipif(sys.platform != "win32" or textreader.windows_reader() is None, reason="Windows has no text reader here")


def page(words: list[str], blurry: bool = False) -> np.ndarray:
    image = np.full((60 + 50 * len(words), 700, 3), 255, np.uint8)
    for i, line in enumerate(words):
        cv2.putText(image, line, (30, 60 + 50 * i), cv2.FONT_HERSHEY_SIMPLEX, 1, (20, 20, 20), 2, cv2.LINE_AA)
    return cv2.GaussianBlur(image, (0, 0), 2.5) if blurry else image


@here
def test_words_and_their_places_are_found():
    lines = TextReader().read(page(["Invoice number 48213", "", "Delivery on Tuesday"]))
    assert [x.text for x in lines] == ["Invoice number 48213", "Delivery on Tuesday"]
    x, y, w, h = lines[0].box
    assert abs(x - 30) < 8 and 30 < y < 45 and 300 < w < 400 and 15 < h < 40
    assert 15 < lines[0].letter_height < 40


@here
def test_it_starts_with_the_few_settings_an_ai_app_gives(monkeypatch):
    from mcp.client.stdio import get_default_environment
    few = get_default_environment()
    for name in list(os.environ):
        if name.upper() not in {n.upper() for n in few}:
            monkeypatch.delenv(name)
    helper = winreader.Helper()
    assert helper.ready
    helper.close()


def test_its_script_needs_no_module():
    commands = set(re.findall(r"\b[A-Z][a-z]+-[A-Z][A-Za-z]+\b", winreader.SCRIPT))
    assert commands <= {"Where-Object"}, commands          # part of PowerShell itself


@here
def test_several_pictures_at_once_share_one_reader():
    textreader._windows_reader.cache_clear()
    with ThreadPoolExecutor(4) as pool:
        assert len({id(r) for r in pool.map(lambda _: textreader.windows_reader(), range(4))}) == 1


@here
def test_an_empty_picture_has_no_words():
    assert TextReader().read(np.full((400, 600, 3), 128, np.uint8)) == []


@here
def test_a_helper_that_ended_is_replaced():
    reader = textreader.windows_reader()
    reader.read(np.full((60, 60), 255, np.uint8))
    for helper in reader.all:
        helper.process.kill()
        helper.process.wait()
    for _ in range(3):
        try:
            assert reader.read(np.full((60, 60), 255, np.uint8)) == []
        except RuntimeError:
            continue
    assert "Tuesday" in " ".join(x.text for x in TextReader().read(page(["See you on Tuesday"])))


class Pretend:
    def __init__(self, lines=(), broken=False):
        self.lines, self.broken, self.asked = lines, broken, 0

    def read(self, gray):
        self.asked += 1
        if self.broken:
            raise RuntimeError("stopped")
        return self.lines


@pytest.fixture
def both(monkeypatch):
    """A reader for which Tesseract always answers "from tesseract"."""
    def made(windows, tesseract=True):
        monkeypatch.setattr(textreader, "windows_reader", lambda: windows)
        reader = TextReader()
        reader.tesseract = tesseract

        class Engine:
            class Output:
                DICT = "dict"

            @staticmethod
            def image_to_data(*a, **k):
                return {"text": ["from", "tesseract"], "conf": [90, 90], "block_num": [1, 1], "par_num": [1, 1],
                        "line_num": [1, 1], "left": [10, 60], "top": [10, 10], "width": [40, 90], "height": [20, 20]}
        reader._engine = Engine
        return reader
    return made


SHARP, BLURRY = page(["Sharp letters here"]), page(["Sharp letters here"], blurry=True)
SEEN = [[(80, 80, 600, 60, "windows")]]


def test_sharp_words_come_from_windows_and_blurry_ones_from_tesseract(both):
    reader = both(Pretend(SEEN))
    assert [x.text for x in reader.read(SHARP)] == ["windows"]
    assert [x.text for x in reader.read(BLURRY)] == ["from tesseract"]


def test_blurry_words_are_still_read_without_tesseract(both):
    assert [x.text for x in both(Pretend(SEEN), tesseract=False).read(BLURRY)] == ["windows"]


def test_a_blurry_video_is_not_read_twice_all_the_time(both):
    windows = Pretend(SEEN)
    reader = both(windows)
    for _ in range(60):
        assert [x.text for x in reader.read(BLURRY)] == ["from tesseract"]
    assert 3 <= windows.asked < 12
    for _ in range(25):
        reader.read(SHARP)
    assert [x.text for x in reader.read(SHARP)] == ["windows"]      # it notices that the picture is sharp again


def test_tesseract_steps_in_when_windows_fails(both):
    assert [x.text for x in both(Pretend(broken=True)).read(SHARP)] == ["from tesseract"]
    with pytest.raises(RuntimeError):                               # counted as unread by whoever asked
        both(Pretend(broken=True), tesseract=False).read(SHARP)


def test_columns_are_kept_apart_and_degrees_repaired(both):
    row = [(10, 10, 60, 20, "Ada"), (76, 10, 60, 20, "Byron"), (400, 10, 60, 20, "770F")]
    assert [[w[4] for w in part] for part in apart(row)] == [["Ada", "Byron"], ["770F"]]
    assert [x.text for x in both(Pretend([row])).read(SHARP)] == ["Ada Byron", "77°F"]


def test_hardness_tells_sharp_from_blurry():
    where = [Line("Sharp letters here", (30, 30, 320, 40), 25)]
    gray = lambda image: cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    assert hardness(gray(SHARP), where) > textreader.BLURRY > hardness(gray(BLURRY), where)
    assert hardness(gray(SHARP), []) == 1.0


@here
def test_a_helper_that_ended_while_nobody_looked_is_replaced_at_once():
    """Without Tesseract beside it, reading stayed broken until a restart (found 31 December 2026)."""
    reader = winreader.WindowsReader()
    try:
        picture = np.full((900, 1600), 255, np.uint8)
        assert reader.read(picture) == []
        for helper in reader.all:
            helper.process.kill()
            helper.process.wait()
        assert reader.read(picture) == [] and reader.read(picture) == []
    finally:
        reader.close()


def test_a_zero_taken_for_another_sign_is_repaired_only_in_a_code():
    from changeview.textreader import zeros
    assert zeros("Order PX-4@92 total, px-4Ø92, AB-7@@0.") == "Order PX-4092 total, px-4092, AB-7000."
    for left in ("john1990@163.com", "ab-1@163.com", "jo-2@3x", "react@18", "100@52.30", "2@5.99", "user2@10.0.0.1", "4Ø12",
                 "@anna2", "RØDØL Ø1 2 Ø", "SØNDAG-1", "løøø"):
        assert zeros(left) == left
