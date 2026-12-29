"""The sharp picture without empty space: nothing may get lost, move or be shrunk, and every position must lead back to its place."""

import cv2
import numpy as np
import pytest

from changeview.tight import Shown, even_run, tight, whole
from changeview.tokens import image_tokens

FONT = cv2.FONT_HERSHEY_SIMPLEX


def put(image, text, x, y, size=0.4, color=(30, 30, 30)):
    cv2.putText(image, text, (x, y), FONT, size, color, 1, cv2.LINE_AA)


def app(width=1920, height=1080):
    image = np.full((height, width, 3), 250, np.uint8)
    image[:32] = 230
    image[32:, :220] = (60, 40, 30)
    put(image, "Ledger", 14, 21)
    for i, name in enumerate(("Inbox", "Drafts", "Archive")):
        put(image, name, 30, 90 + 60 * i, color=(230, 230, 230))
    for i in range(9):
        put(image, f"Order {4100 + i * 37}", 300, 130 + 40 * i)
        put(image, f"{71 + i * 13}.50", 1500, 130 + 40 * i)
    put(image, "84.2", 1000, 800, 2.4)
    put(image, "Offer ends 7 May", 300, 1000, 0.38, (205, 205, 205))      # faint
    return image


SPOTS = [(45, 86), (330, 126), (1510, 126), (330, 446), (1040, 780), (320, 997)]


def test_nothing_is_shrunk_or_moved_past_something_else():
    image, shown = app(), tight(app())
    assert shown.squeezed and shown.scale == 1 and shown.tokens < 1400
    sent = [tuple(map(round, shown.from_screen(*s))) for s in SPOTS]
    for a, u in zip(SPOTS, sent):
        assert shown.to_screen(*u) == a
        assert (shown.image[u[1], u[0]] == image[a[1], a[0]]).all()
        for b, v in zip(SPOTS, sent):
            assert all((p < q) == (r < s) for p, q, r, s in zip(a, b, u, v))


def test_faint_text_is_kept():
    shown = tight(app())
    x, y = map(round, shown.from_screen(300, 990))
    assert shown.image[y:y + 12, x:x + 90].min() < 225


def test_a_full_or_empty_screen_is_sent_whole():
    busy = np.random.default_rng(1).integers(0, 255, (1080, 1920, 3), np.uint8)
    for image in (busy, np.full((1080, 1920, 3), 200, np.uint8)):
        shown = tight(image)
        assert not shown.squeezed and shown.image.shape == image.shape
        assert shown.to_screen(700, 300) == (700, 300)


@pytest.mark.parametrize("tier,size", [("high", (3840, 2160)), ("standard", (1920, 1080)), ("high", (5120, 1440))])
def test_large_screens_are_shrunk_here_and_not_by_the_model(tier, size):
    image = cv2.resize(np.random.default_rng(2).integers(0, 255, (54, 96, 3), np.uint8), size, interpolation=cv2.INTER_NEAREST)
    shown = whole(image, tier)
    height, width = shown.image.shape[:2]
    edge, most = (2576, 4784) if tier == "high" else (1568, 1568)
    assert max(width, height) <= edge and -(-width // 28) * -(-height // 28) <= most
    assert image_tokens(width, height, tier) == -(-width // 28) * -(-height // 28)
    x, y = shown.to_screen(*shown.from_screen(size[0] * 0.8, size[1] * 0.6))
    assert abs(x - size[0] * 0.8) < 2 and abs(y - size[1] * 0.6) < 2


def plan(bars=True, shaded=False):
    """Twelve weeks between even lines, as in a time chart. Without bars, but with words between the lines, it is a table."""
    image = np.full((1080, 1920, 3), 255, np.uint8)
    lines = [400 + 115 * i for i in range(13)]
    for i, x in enumerate(lines[:-1]):
        put(image, f"W{14 + i}", x + 40, 80)
    for r in range(10):
        y = 120 + 44 * r
        put(image, f"Task number {r}", 40, y + 18)
        if bars:
            start = (r * 5) % 9
            image[y:y + 24, lines[start] + 4:lines[start + 2 + r % 2] - 4] = (90, 160, 60 + 15 * r)
        elif shaded and r % 2:
            image[y - 8:y + 32, 380:1900] = (245, 235, 225)
        if not bars:
            for i in (0, 3, 4, 9):
                put(image, f"{r}{i}", lines[i] + 8, y + 18)
    for x in lines:
        column = image[100:560, x]
        column[(column == 255).all(axis=1)] = 225                      # the lines run behind the bars
    return image, lines


def widths(shown: Shown, lines):
    return np.diff([shown.from_screen(x, 100)[0] for x in lines])


def test_equal_weeks_stay_equal():
    image, lines = plan()
    shown = tight(image)
    assert shown.squeezed and np.ptp(widths(shown, lines)) <= 1
    assert shown.image.shape[0] < 800                                 # the empty rows are still taken out


@pytest.mark.parametrize("shaded", [False, True])
def test_a_table_has_even_lines_too_but_is_still_squeezed(shaded):
    image, lines = plan(bars=False, shaded=shaded)
    shown = tight(image)
    assert shown.squeezed and np.ptp(widths(shown, lines)) > 10


def test_even_run():
    assert even_run([10, 110, 210, 250, 310, 410, 900]) == [10, 110, 210, 310, 410]
    assert even_run([10, 15, 21]) == [] and even_run([]) == []
