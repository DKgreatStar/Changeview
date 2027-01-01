"""Exact change pictures: only what changed, without the background around it."""
import cv2
import numpy as np
import pytest

from changeview import exact
from changeview.config import Config
from changeview.frames import Frame
from changeview.pipeline import Pipeline


def screen(total="$1,284.50", state=""):
    image = np.full((1080, 1920, 3), 255, np.uint8)
    cv2.putText(image, f"Total: {total}", (1300, 300), cv2.FONT_HERSHEY_SIMPLEX, 1, (20, 20, 20), 2, cv2.LINE_AA)
    cv2.rectangle(image, (1300, 330), (1700, 380), (90, 90, 90), 1)
    cv2.putText(image, state, (200, 800), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1, cv2.LINE_AA)
    return image


def crops(tmp_path, *images, **settings):
    line = Pipeline(tmp_path / "s", Config(use_backup=False, use_text_reader=False, max_hold_seconds=0, **settings))
    for t, image in enumerate(images):
        line.step(Frame(float(t), image))
    line.pool.shutdown()
    return [e for e in line.session.events if e.kind == "crop"]


def test_only_the_line_that_changed_is_sent(tmp_path):
    (event,) = crops(tmp_path, screen(), screen("$1,294.50"))
    x, y, w, h = event.box
    across = np.nonzero((screen("$1,294.50")[260:320] < 250).any(axis=(0, 2)))[0]
    assert x <= across.min() and x + w > across.max()    # the label is kept, and the whole amount
    assert y + h < 330 and h < 45                        # the box below did not change, so it is left out
    (old,) = crops(tmp_path / "old", screen(), screen("$1,294.50"), crop_style="context")
    assert event.tokens < 0.6 * old.tokens
    assert "x=" in event.note and "y=" in event.note


def test_something_that_disappeared_is_still_sent(tmp_path):
    (event,) = crops(tmp_path, screen(state="Phone number is too short"), screen())
    assert event.box[1] < 800 < event.box[1] + event.box[3] + 5


def test_filmed_pictures_keep_their_surroundings(tmp_path):
    noise = np.random.default_rng(1).normal(0, 1, (68, 120, 3)).astype(np.float32)
    film = np.clip(cv2.resize(noise, (1920, 1080), interpolation=cv2.INTER_CUBIC) * 45 + 110, 0, 255).astype(np.uint8)
    moved = film.copy()
    moved[500:530, 900:940] = 255 - moved[500:530, 900:940]
    (event,) = crops(tmp_path, film, moved)
    assert event.size[0] >= 224 and event.size[1] >= 112


@pytest.mark.parametrize("size", [0.45, 0.7, 1.5])
def test_letters_are_never_made_too_small(size):
    image = np.full((120, 700, 3), 255, np.uint8)
    cv2.putText(image, "Blocked $894", (10, 80), cv2.FONT_HERSHEY_SIMPLEX, size, (0, 0, 0), 1, cv2.LINE_AA)
    high = 21 * size                                     # a capital of this font
    assert high * exact.shrink_to(image, 0.5) >= min(high, 7) - 0.01


def test_a_text_reader_that_fails_leaves_the_picture():
    class Broken:
        tesseract = True

        def read_block(self, image):
            raise RuntimeError
    assert exact.words_of(Broken(), screen()[270:310, 1290:1600]) == ("", 0.0)


def test_what_left_nothing_behind_is_told_in_words_not_as_a_blank_picture(tmp_path):
    (event,) = crops(tmp_path, screen(state="Phone number is too short"), screen())
    assert event.image is None and event.tokens == 0
    assert "gone, now empty" in event.note and "x=" in event.note and event.t == 1.0


def test_a_faint_mark_or_a_new_colour_is_still_a_picture(tmp_path):
    faint = screen()
    cv2.putText(faint, "draft", (200, 800), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (244, 244, 244), 1, cv2.LINE_AA)
    (event,) = crops(tmp_path, screen(state="Phone number is too short"), faint)
    assert event.image
    red = screen()
    cv2.rectangle(red, (150, 760), (700, 840), (0, 0, 220), -1)
    assert not exact.emptied(red[780:820, 200:600], screen(state="Saved")[780:820, 200:600])
