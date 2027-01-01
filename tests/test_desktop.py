"""The desktop mode through a real MCP client. The live screen is always replaced by a made-up one."""

import asyncio
import base64
import json
import re

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import mcp_server
from changeview.cli import main, mcp_config
from changeview.desktop import MOST_FILES, build_desktop_server

from test_tight import app, put


class Desk:
    """A screen that a test can change between looks."""

    def __init__(self, monkeypatch, tmp_path):
        self.image, self.folder = app(), tmp_path
        monkeypatch.setattr(mcp_server, "grab_screen", lambda monitor: self.image.copy())

    def run(self, *steps, config=None):
        """Each step is (tool, arguments) or something to do to the screen. Gives (texts, pictures, failed) per tool."""
        async def go():
            answers = []
            async with Client(build_desktop_server([str(self.folder)], config)) as client:
                for step in steps:
                    if callable(step):
                        step(self.image)
                        continue
                    r = await client.call_tool(*step)
                    answers.append(([c.text for c in r.content if c.type == "text"],
                                    [cv2.imdecode(np.frombuffer(base64.b64decode(c.data), np.uint8), 1) for c in r.content if c.type == "image"],
                                    r.is_error if hasattr(r, "is_error") else r.isError))
            return answers
        return asyncio.run(go())


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


LOOK = ("look_at_screen", {})


def where(text):
    return tuple(int(v) for v in re.findall(r"[xy]=(\d+)", text)[:2])


def test_it_only_looks():
    async def names():
        async with Client(build_desktop_server(["."])) as client:
            return {t.name: (t.annotations.read_only_hint if hasattr(t.annotations, "read_only_hint") else t.annotations.readOnlyHint)
                    for t in (await client.list_tools()).tools}
    assert asyncio.run(names()) == {"read_app": True, "look_at_screen": True, "view_screenshot": True, "zoom": True, "screen_position": True}


def test_first_all_then_only_what_changed(desk):
    def change(image):
        image[430:460, 290:420] = 250
        put(image, "Order 9999", 300, 450)
    first, same, part, after = desk.run(LOOK, LOOK, change, LOOK, LOOK)
    assert "Picture 1, monitor 1." in first[0][0] and "1920x1080" in first[0][0] and len(first[1]) == 1
    assert not same[1] and "Nothing has visibly changed" in same[0][0]
    assert len(part[1]) == 1 and part[1][0].shape[1] < 400 and "as in picture 1" in part[0][0] and "Picture 2" in part[0][1]
    assert not after[1]


def test_positions_lead_to_the_real_screen(desk):
    def change(image):
        put(image, "New note", 1500, 1000)
    first, part = desk.run(LOOK, change, LOOK)
    asked = []
    for number, picture in ((1, first[1][0]), (2, part[1][0])):
        template = app()[118:134, 1498:1545] if number == 1 else None
        if number == 1:
            _, _, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(picture, template, cv2.TM_CCOEFF_NORMED))
            asked.append(((number, x, y), (1498, 118)))
        else:
            ys, xs = np.nonzero(picture.min(axis=2) < 120)
            real_y, real_x = np.nonzero(desk.image[980:1010, 1490:1600].min(axis=2) < 120)
            asked.append(((number, int(xs.min()), int(ys.min())), (1490 + real_x.min(), 980 + real_y.min())))
    desk.image = app()
    answers = desk.run(LOOK, change, LOOK, *[("screen_position", dict(picture=n, x=x, y=y)) for (n, x, y), _ in asked])
    for (texts, _, failed), (_, real) in zip(answers[2:], asked):
        assert not failed and "monitor 1" in texts[0]
        assert np.abs(np.subtract(where(texts[0]), real)).max() <= 1


def test_a_position_on_a_screen_that_is_gone_is_refused(desk):
    def other(image):
        image[:] = 255 - image
    *_, whole, old, new, never = desk.run(LOOK, other, LOOK, ("screen_position", dict(picture=1, x=9, y=9)),
                                          ("screen_position", dict(picture=2, x=9, y=9)), ("screen_position", dict(picture=7, x=9, y=9)))
    assert "Picture 2, monitor 1." in whole[0][0]
    assert old[2] and "out of date" in old[0][0] and not new[2] and never[2] and "no picture 7" in never[0][0]


def test_outside_the_picture_is_refused(desk):
    _, far, none = desk.run(LOOK, ("screen_position", dict(picture=1, x=5000, y=9)), ("zoom", dict(picture=1, x=9, y=9, width=0, height=5)))
    assert far[2] and "outside picture 1" in far[0][0] and none[2]


def test_zoom_shows_the_original_pixels(desk):
    def change(image):
        put(image, "New note", 1500, 1000)
    first, part, near, small = desk.run(LOOK, change, LOOK, ("zoom", dict(picture=1, x=0, y=0, width=120, height=30)),
                                        ("zoom", dict(picture=2, x=10, y=10, width=100, height=40)))
    assert not near[2] and not small[2]
    want = cv2.resize(part[1][0][10:51, 10:111], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    assert np.abs(small[1][0][:80, :200].astype(int) - want[:80, :200]).max() <= 3


def test_zoom_of_an_old_picture_says_when_a_newer_one_differs(desk):
    def change(image):
        put(image, "New note", 1500, 1000)
    def all_of_it(number):
        return ("zoom", dict(picture=number, x=0, y=0, width=100_000, height=100_000))
    first, before, part, after, new, corner = desk.run(
        LOOK, all_of_it(1), change, LOOK, all_of_it(1), all_of_it(2), ("zoom", dict(picture=1, x=0, y=0, width=120, height=30)))
    assert "newer" not in before[0][0]
    assert after[0][0].startswith("Picture 2 is newer and shows this area differently. Close-up of picture 1,")
    assert "newer" not in new[0][0] and "newer" not in corner[0][0]


def test_many_small_changes_end_in_one_fresh_picture(desk):
    steps = []
    for i in range(12):
        steps += [lambda image, i=i: put(image, f"line {i}", 600, 560 + 30 * i), LOOK]
    texts = [a[0][0] for a in desk.run(LOOK, *steps)]
    assert sum(t.startswith("Picture") for t in texts) == 2 and sum(t.startswith("Only this") for t in texts) == 11


def test_a_screenshot_file_and_the_live_screen_do_not_mix(desk):
    cv2.imwrite(str(desk.folder / "one.png"), app())
    live, file, same, place = desk.run(LOOK, ("view_screenshot", {"path": "one.png"}), LOOK, ("screen_position", dict(picture=2, x=20, y=15)))
    assert "Picture 2, one.png." in file[0][0] and len(file[1]) == 1 and not same[1] and "one.png" in place[0][0]


def test_old_screenshots_make_room_but_the_live_screen_stays(desk):
    cv2.imwrite(str(desk.folder / "one.png"), app())
    files = [("view_screenshot", {"path": "one.png"})] * (MOST_FILES + 1)
    answers = desk.run(LOOK, *files, *[("screen_position", dict(picture=n, x=20, y=15)) for n in (1, 2, 3)])
    assert [a[2] for a in answers[-3:]] == [False, True, False]


def test_files_outside_the_folder_stay_closed(desk, tmp_path_factory):
    secret = tmp_path_factory.mktemp("other") / "secret.png"
    cv2.imwrite(str(secret), app())
    (answer,) = desk.run(("view_screenshot", {"path": str(secret)}))
    assert answer[2] and "outside the folders" in answer[0][0]


def test_a_picture_too_heavy_for_one_answer_keeps_its_positions(desk):
    desk.image = np.random.default_rng(4).integers(0, 255, (1080, 1920, 3), np.uint8)
    look, place = desk.run(LOOK, ("screen_position", dict(picture=1, x=300, y=200)))
    rows, cols = look[1][0].shape[:2]
    assert not place[2] and np.abs(np.subtract(where(place[0][0]), (300 * 1920 / cols, 200 * 1080 / rows))).max() <= 2


def test_command_line(capsys):
    config = json.loads(mcp_config(["."], False, desktop=True))["mcpServers"]
    assert list(config) == ["changeview-desktop"] and config["changeview-desktop"]["args"][-1] == "--desktop"
    assert main(["mcp-config", "--desktop", "--web"]) == 1 and "mode of its own" in capsys.readouterr().err
