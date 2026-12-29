"""Moving videos: captions read from every frame, one picture for every camera shot."""

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")

from changeview.captions import shots_and_captions
from changeview.config import Config
from changeview.textreader import TextReader

from test_mcp import folder, run  # noqa: F401  (folder is a fixture)

needs_reader = pytest.mark.skipif(not TextReader().available, reason="Tesseract is not installed")
LINES = ["The harbor closed", "before breakfast", "nobody told her", "about the storm"]
STYLES = {"white": ((255, 255, 255), (0, 0, 0)), "yellow": ((0, 220, 255), (0, 0, 0)),
          "dark": ((20, 20, 20), (250, 250, 250)), "bare": ((255, 255, 255), None)}


def scenery(shot: int, i: int, height=720, width=1280) -> np.ndarray:
    """A background that never stands still, with its own colors in every shot."""
    x, y = np.meshgrid(np.arange(width), np.arange(height))
    wave = np.sin((x + 23 * i) / (31 + 9 * shot)) * np.cos((y - 17 * i) / (45 + 5 * shot))
    base = np.array([(150, 60, 40), (40, 130, 60), (50, 60, 150)][shot % 3], float)
    return np.clip(base + wave[..., None] * 60, 0, 255).astype(np.uint8)


def film(path, style="", lines=LINES, each=12, fps=12):
    """One shot for every two lines, `each` frames for every line."""
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
    for n, line in enumerate(lines):
        for i in range(each):
            image = scenery(n // 2, n * each + i)
            if style:
                ink, around = STYLES[style]
                (w, h), _ = cv2.getTextSize(line, cv2.FONT_HERSHEY_SIMPLEX, 1.6, 4)
                at = (640 - w // 2, 600)
                if style == "dark":
                    cv2.rectangle(image, (at[0] - 20, 600 - h - 20), (at[0] + w + 20, 625), around, -1)
                elif around:
                    mark = cv2.putText(np.zeros(image.shape[:2], np.uint8), line, at, cv2.FONT_HERSHEY_SIMPLEX,
                                       1.6, 255, 4)
                    image[cv2.dilate(mark, np.ones((11, 11), np.uint8)) > 0] = around
                cv2.putText(image, line, at, cv2.FONT_HERSHEY_SIMPLEX, 1.6, ink, 4, cv2.LINE_AA)
            out.write(image)
    out.release()
    return path


@needs_reader
@pytest.mark.parametrize("style", STYLES)
def test_captions_are_read_over_moving_scenery(tmp_path, style):
    part, = shots_and_captions(film(tmp_path / "a.mp4", style), 0, 99)
    read = [line.split(" ", 1)[1].replace(" (?)", "").lower() for line in part.text.split("\n")]
    assert read == [line.lower() for line in LINES]
    assert part.text.split("\n")[1].startswith("0:01.0")


@needs_reader
def test_captions_that_move_around_the_picture_are_read(tmp_path):
    """Boxes at a new height and side every time, as in many short videos."""
    out = cv2.VideoWriter(str(tmp_path / "a.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 12, (720, 1280))
    lines = LINES + ["until the evening"]
    for n, line in enumerate(lines):
        x, y = [(40, 250), (150, 1100), (60, 640), (170, 420), (30, 900)][n]
        for i in range(18):
            image = scenery(n // 2, n * 18 + i, 1280, 720)
            (w, h), _ = cv2.getTextSize(line, cv2.FONT_HERSHEY_SIMPLEX, 1.4, 4)
            cv2.rectangle(image, (x - 20, y - h - 20), (x + w + 20, y + 25), (120, 30, 90), -1)
            out.write(cv2.putText(image, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 4, cv2.LINE_AA))
    out.release()
    text = "\n".join(p.text for p in shots_and_captions(tmp_path / "a.mp4", 0, 99))
    assert [line.split(" ", 1)[1].replace(" (?)", "").lower() for line in text.split("\n")] == [s.lower() for s in lines]


def test_every_shot_gets_one_picture(tmp_path):
    part, = shots_and_captions(film(tmp_path / "a.mp4"), 0, 99)
    assert part.picture.shape[:2] == (292, 960)            # two shots, so two pictures side by side
    assert part.text == "" and part.tokens < 1000


def test_scenery_is_not_read_as_captions_and_a_stretch_can_be_chosen(tmp_path):
    parts = shots_and_captions(film(tmp_path / "a.mp4", lines=LINES * 2), 2, 4)
    assert [p.text for p in parts] == [""] and parts[0].start == 2
    assert shots_and_captions(film(tmp_path / "b.mp4"), 50, 60) == []


@needs_reader
def test_the_tool_and_when_it_is_suggested(folder):
    film(folder / "film.mp4", "white", LINES * 2)
    (_, opened), = run(folder, ("open_recording", {"path": "film.mp4"}))
    assert "moving_video" in opened[0]
    name = opened[0].split("name: ")[1].split("\n")[0]
    whole, late, steps = run(folder, ("moving_video", {"recording": name}),
                             ("moving_video", {"recording": name, "start_seconds": 6}),
                             ("open_recording", {"path": "steps"}))
    assert not whole[0] and "Trust them" in whole[1][0] and "nobody told her" in whole[1][3].lower()
    assert "0:06.0" in late[1][1] and "before breakfast" not in late[1][-1].lower()
    assert "moving_video" not in steps[1][0]
    still = steps[1][0].split("name: ")[1].split("\n")[0]
    (failed, parts), = run(folder, ("moving_video", {"recording": still}))
    assert failed and "video file" in parts[0]


def test_a_file_works_without_opening_it_first(folder):
    film(folder / "film.mp4", each=4)
    direct, outside = run(folder, ("moving_video", {"recording": "film.mp4"}),
                          ("moving_video", {"recording": "../other.mp4"}))
    assert not direct[0] and direct[1][0].startswith("film.mp4, 0:00.0 to 0:01.3") and outside[0]


@needs_reader
def test_a_closer_look_at_a_file_needs_no_preparation(folder, monkeypatch):
    """An AI that checks one moment must not be sent off to prepare the whole video."""
    film(folder / "film.mp4", "white", LINES * 2)
    monkeypatch.setattr("changeview.mcp_server.Recordings.open", lambda *_: pytest.fail("prepared the whole video"))
    brief, seen, found, close, late, outside = run(
        folder, ("moving_video", {"recording": "film.mp4"}),
        ("look_closer", {"recording": "film.mp4", "see": ["0:00.5", "0:02.5", "0:03.5"]}),
        ("look_closer", {"recording": "film.mp4", "find": ["breakfast", "zebra"]}),
        ("zoom", {"source": "film.mp4", "seconds": 2.5, "x": 100, "y": 380, "width": 700, "height": 120}),
        ("look_closer", {"recording": "film.mp4", "see": ["9:00"]}),
        ("look_closer", {"recording": "../other.mp4", "see": ["0:01"]}))
    assert "need no second look" in brief[1][-1]
    assert not seen[0] and seen[1][0] == "film.mp4 at 0:00.5, 0:02.5, 0:03.5:" and len(seen[1]) == 3
    assert not found[0] and "before breakfast" in found[1][0].lower() and "not found" in found[1][1]
    assert not close[0] and close[1][0].startswith("Close-up of film.mp4 at 0:02.5")
    assert not late[0] and late[1][0].startswith("film.mp4 at 0:08")
    assert outside[0]


def test_without_a_backup_it_says_so(folder):
    film(folder / "film.mp4", each=4)
    (_, opened), = run(folder, ("open_recording", {"path": "film.mp4"}), config=Config(use_backup=False))
    name = opened[0].split("name: ")[1].split("\n")[0]
    (failed, parts), = run(folder, ("moving_video", {"recording": name}), config=Config(use_backup=False))
    assert failed and "backup" in parts[0]
