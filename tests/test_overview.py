"""The storyboard of a whole recording."""

import cv2
import numpy as np
import pytest

from changeview import overview as ov
from changeview.backup import BackupStore
from changeview.tokens import image_tokens

from test_changeview import screen


def store(tmp_path, pictures, words=(), every=5):
    backup = BackupStore(tmp_path / "backup")
    for i, picture in enumerate(pictures):
        backup.add_thumbnail(i * every, picture)
    for t, kind, text in words:
        backup.add(t, kind, text)
    backup.close()
    return tmp_path


def slide(color, seed=0):
    picture = np.full((360, 640, 3), color, np.uint8)
    cv2.rectangle(picture, (40 + 90 * seed, 60), (240 + 90 * seed, 280), (255 - color,) * 3, -1)
    return picture


def test_scenes_and_returning_views(tmp_path):
    pictures = [slide(20)] * 4 + [slide(200, 1)] * 4 + [slide(20)] * 4
    page, = ov.overview(store(tmp_path, pictures), 60)
    lines = page.text.split("\n")
    assert [line.split(" ")[0] for line in lines] == ["#1", "#2", "#3"]
    assert "looks like #1" in lines[2] and lines[1].startswith("#2 0:20-0:40")
    assert page.picture.shape[1] == 640                                # two pictures, not three


@pytest.mark.parametrize("pictures", [12, 30])
def test_moving_footage_stays_within_the_limit(tmp_path, pictures):
    noise = np.random.default_rng(1)
    looks = [cv2.resize(noise.integers(0, 255, (6, 8, 3), np.uint8), (640, 360)) for _ in range(200)]
    pages = ov.overview(store(tmp_path, looks), 1000, pictures)
    assert sum(p.text.count("#") for p in pages) == pictures
    assert pages[-1].text.split("\n")[-1].endswith("-16:40")
    assert sum(p.tokens for p in pages) < pictures * 130


def test_quick_cuts_get_more_but_smaller_pictures(tmp_path):
    noise = np.random.default_rng(2)
    looks = [cv2.resize(noise.integers(0, 255, (6, 8, 3), np.uint8), (640, 360)) for _ in range(120)]
    pages = ov.overview(store(tmp_path, looks), 600)
    assert all(p.picture.shape[1] <= ov.SMALL_COLUMNS * ov.SMALL_WIDTH for p in pages)
    assert sum(p.text.count("#") for p in pages) == 13              # still one text for about 45 seconds
    assert 13 * 60 < sum(p.tokens for p in pages) < 13 * ov.MOST_LOOKS * 45


def test_quick_cuts_in_a_tall_video(tmp_path):
    noise = np.random.default_rng(4)
    looks = [cv2.resize(noise.integers(0, 255, (8, 5, 3), np.uint8), (360, 640)) for _ in range(120)]
    pages = ov.overview(store(tmp_path, looks), 600)
    assert all(p.picture.shape[1] <= 960 for p in pages)
    assert sum(image_tokens(p.picture.shape[1], p.picture.shape[0]) for p in pages) < 13 * ov.MOST_LOOKS * 35


def test_a_calm_recording_keeps_one_picture_for_every_scene(tmp_path):
    pages = ov.overview(store(tmp_path, [slide(20 + 30 * (i // 10), i // 10) for i in range(60)]), 300)
    assert len(pages) == 1 and pages[0].picture.shape[:2] == (2 * (180 + 18), 960)


def test_words_and_speech_land_in_their_scene(tmp_path):
    pictures = [slide(20)] * 4 + [slide(200, 1)] * 4
    page, = ov.overview(store(tmp_path, pictures, [
        (0, "screen text", "Quarterly plan"), (5, "screen text", "Quarterly plan"), (3, "speech", "hello there"),
        (20, "screen text", "Budget 2027"), (20, "screen text", "~- |} ;"), (25, "speech", "now the money")]), 40)
    first, second = page.text.split("#2")
    assert first.count("Quarterly plan") == 1 and "Said: hello there" in first
    assert "Budget 2027" in second and "Said: now the money" in second and "|}" not in second


def test_a_drawing_is_shown_when_it_is_most_complete(tmp_path):
    looks = []
    for i in range(6):
        picture = np.full((360, 640, 3), 255, np.uint8)
        cv2.putText(picture, "abcdef"[:i + 1], (40, 200), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 8)
        looks.append(picture)
    found = ov.choose([ov.feature(p) for p in looks], [0, 5, 10, 15, 20, 25], 30, 1)
    assert found[-1].look >= 4


def test_one_part_can_be_seen_in_more_detail(tmp_path):
    looks = [slide(20 + i, i % 4) for i in range(100)]
    folder = store(tmp_path, looks)
    page, = ov.overview(folder, 500, start=100, end=130)
    assert page.text.startswith("#1 1:40-") and "-2:10" in page.text.split("\n")[-1]


def test_an_hour_costs_a_small_part_of_full_pictures(tmp_path):
    kinds = [cv2.resize(screen(str(i)), (320, 180)) for i in range(18)]
    looks = [kinds[i // 40] for i in range(720)]
    pages = ov.overview(store(tmp_path, looks), 3600)
    assert sum(p.tokens for p in pages) * 50 < 720 * image_tokens(1920, 1080)
