"""The empty-space remover must never lose anything without noticing."""

import cv2
import numpy as np
import pytest

from changeview.compact import MAX_MISSING, MAX_WRONG_AREA, _compare, attempts, compact
from changeview.pipeline import describe
from changeview.tokens import image_tokens

from test_changeview import play, screen

FONT = cv2.FONT_HERSHEY_SIMPLEX


def cards(count=6, page=(246, 243, 242)):
    image = np.full((1080, 1920, 3), page, np.uint8)
    for i in range(count):
        top = 100 + i * 120
        cv2.rectangle(image, (60, top), (1300, top + 80), (255, 255, 255), -1)
        cv2.putText(image, f"Invoice {1000 + i * 37}", (90, top + 50), FONT, 0.9, (40, 40, 40), 2, cv2.LINE_AA)
        cv2.putText(image, f"${20 + i * 61}.35", (1120, top + 50), FONT, 0.9, (40, 40, 40), 2, cv2.LINE_AA)
    return image


def test_sparse_screen_gets_much_cheaper():
    packed = compact(cards())
    assert packed.tokens < 0.7 * image_tokens(960, 540)
    assert packed.wrong_area <= MAX_WRONG_AREA and packed.missing <= MAX_MISSING


def test_notes_describe_the_empty_space():
    notes = compact(cards()).notes
    assert "Background #f2f3f6" in notes
    assert "#ffffff x30 w620 h40 y 50 to 350 every 60" in notes     # six even cards become one rule


def test_every_piece_has_a_position():
    packed = compact(cards())
    listed = packed.notes.split("1, 2, 3...: ")[1].rstrip(".").split(", ")
    assert len(listed) == packed.pieces
    assert "45 " in " ".join(listed)                                 # text at x=90 is x=45 when halved


def test_rebuilt_screen_matches():
    good = [rebuilt for packed, rebuilt in attempts(cards()) if packed.wrong_area <= MAX_WRONG_AREA]
    small = cv2.resize(cards(), (960, 540), interpolation=cv2.INTER_AREA)
    assert good and np.abs(good[0].astype(int) - small.astype(int)).mean() < 1.5


@pytest.mark.parametrize("what", ["word", "box"])
def test_check_notices_when_something_is_lost(what):
    real = cv2.resize(cards(), (960, 540), interpolation=cv2.INTER_AREA)
    damaged = real.copy()
    if what == "word":
        damaged[50:90, 40:200] = 255                                  # one invoice name is gone
    else:
        damaged[290:330, 30:651] = np.where(damaged[290:330, 30:651] > 250, 243, damaged[290:330, 30:651])
    wrong_area, missing = _compare(real, damaged)
    assert wrong_area > MAX_WRONG_AREA or missing > MAX_MISSING


def test_busy_picture_is_left_alone():
    noise = np.random.default_rng(1).integers(0, 255, (270, 480, 3), dtype=np.uint8)
    photo = cv2.resize(noise, (1920, 1080), interpolation=cv2.INTER_CUBIC)
    assert compact(photo) is None


def test_blank_screen_does_not_crash():
    assert compact(np.full((1080, 1920, 3), 200, np.uint8)) is None


def test_small_screenshots_are_not_enlarged():
    image = cv2.resize(cards(), (800, 450), interpolation=cv2.INTER_AREA)
    for packed, rebuilt in attempts(image):
        assert rebuilt.shape == image.shape


def test_switch_in_a_recording(tmp_path):
    off = play(tmp_path / "off", [cards()] * 8)
    on = play(tmp_path / "on", [cards()] * 8, use_compact=True)
    assert not off.events[0].layout and on.events[0].layout
    assert on.token_comparison()["ChangeView"] < off.token_comparison()["ChangeView"]
    assert "Background" in describe(on.events[0], on)
    assert "Background" not in describe(on.events[0], on, layout=False)


def test_changes_still_work_after_a_packed_picture(tmp_path):
    session = play(tmp_path, [screen("741")] * 8 + [screen("749")] * 8, use_compact=True)
    assert [e.kind for e in session.events] == ["full", "crop", "full"]
