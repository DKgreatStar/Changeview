"""The video mode: three tools that do the ordinary server's work, and the sharp picture of a moment."""
import asyncio
import base64
import json
import time

import cv2
import numpy as np
import pytest
from mcp import Client

from changeview import mcp_server
from changeview.cli import main, mcp_config
from changeview.video import build_video_server
from tests.test_browser import options, pretend, video_answer  # noqa: F401  (pretend is a fixture)
from tests.test_mcp import folder  # noqa: F401


def use(folder, *calls, **more):
    server = build_video_server([str(folder)], sessions=str(folder.parent / "sessions"), **more)

    async def go():
        async with Client(server) as client:
            names, results = [t.name for t in (await client.list_tools()).tools], []
            for name, given in calls:
                reply = await client.call_tool(name, given)
                results.append((bool(reply.is_error), [
                    c.text if c.type == "text" else
                    cv2.imdecode(np.frombuffer(base64.b64decode(c.data), np.uint8), cv2.IMREAD_COLOR) for c in reply.content]))
            return names, results
    return asyncio.run(go())


def test_a_video_in_a_tab_from_start_to_answer(folder, pretend):  # noqa: F811
    pretend.length, pretend.video = 200, video_answer
    port = {"browser_port": options(pretend).get("browser_port", 9222)}
    names, ((failed, first),) = use(folder, ("open_video", {}), **port)
    assert names == ["open_video", "look_closer", "zoom"]
    assert not failed and first[0].startswith("Name of this video: ")
    name = first[0].split("\n")[0].split(": ")[1]
    words = "\n".join(p for p in first if isinstance(p, str))
    for _ in range(150):                       # another server can only open it when it is complete
        if (folder.parent / "sessions" / name / "session.json").exists():
            break
        time.sleep(0.1)
    assert not any(old in words for old in ("whole_recording", "record_tab", "open_recording"))
    _, (again, near, wrong) = use(folder, ("open_video", {"video": name}), ("look_closer", {"video": name, "see": ["1:40"]}),
                                  ("look_closer", {"video": "nothing", "see": [1]}), **port)
    assert not again[0] and not near[0] and sum(not isinstance(p, str) for p in near[1]) == 1
    assert wrong[0] and "Use open_video first" in wrong[1][0]


def test_the_title_works_where_a_name_is_asked_for(folder, pretend):  # noqa: F811
    """An AI gave the title, and lost four calls to errors (found 29 December 2026)."""
    pretend.length, pretend.video = 200, video_answer
    port = {"browser_port": options(pretend).get("browser_port", 9222)}
    see = {"see": ["1:40"]}
    _, results = use(folder, ("open_video", {"video": "orders"}), ("look_closer", {"video": "Orders", **see}),
                     ("look_closer", {"video": "Orders & more - Shop", **see}), ("look_closer", {"video": "", **see}),
                     ("zoom", {"video": "orders & more", "seconds": "1:40"}), ("look_closer", {"video": "cooking", **see}),
                     ("open_video", {"video": "orders"}), **port)
    assert [failed for failed, _ in results] == [False] * 5 + [True, False]
    assert results[0][1][0].endswith("\n") and results[0][1][0].split("\n")[0] == results[6][1][0].split("\n")[0]


def test_one_question_gets_a_short_answer(folder, pretend):  # noqa: F811
    pretend.length, pretend.video = 200, video_answer
    port = {"browser_port": options(pretend).get("browser_port", 9222)}
    _, (whole, none) = use(folder, ("open_video", {"video": "orders"}), ("open_video", {"video": "orders", "find": ["giraffe"]}), **port)
    assert not whole[0] and not none[0]
    assert "Nothing fits those words, so here is the whole text." in "\n".join(p for p in none[1] if isinstance(p, str))


def test_the_same_tab_is_not_prepared_twice(folder, pretend):  # noqa: F811
    pretend.length, pretend.video = 200, video_answer
    port = {"browser_port": options(pretend).get("browser_port", 9222)}
    _, (one, two) = use(folder, ("open_video", {}), ("open_video", {}), **port)
    assert not one[0] and not two[0]
    assert one[1][0].split("\n")[0] == two[1][0].split("\n")[0]
    assert len([p for p in (folder.parent / "sessions").iterdir() if p.is_dir()]) == 1


def test_zoom_uses_the_positions_of_the_sharp_picture(tmp_path):
    steps = tmp_path / "files" / "film"
    steps.mkdir(parents=True)
    for n in range(12):                        # a mark that moves, on a screen twice as wide as the picture
        image = np.full((1080, 1920, 3), 30, np.uint8)
        cv2.rectangle(image, (100 + 140 * n, 700), (180 + 140 * n, 780), (0, 220, 255), -1)
        cv2.rectangle(image, (0, 0), (1919, 60 + 60 * n), (90, 40, 10), -1)
        cv2.imwrite(str(steps / f"{n:02}.png"), image)
    folder = steps.parent
    server = mcp_server.build_server([str(folder)], sessions=str(tmp_path / "sessions"))

    async def go():
        async with Client(server) as c:
            return (await c.call_tool("open_recording", {"path": "film"})).content[0].text
    name = asyncio.run(go()).split("name: ")[1].split("\n")[0]
    _, ((_, near),) = use(folder, ("look_closer", {"video": name, "see": [5]}))
    sharp = next(p for p in near if not isinstance(p, str))
    assert sharp.shape[1] == 960 and 540 < sharp.shape[0] < 720          # full width, and a strip of what is around it
    yellow = np.argwhere((sharp[:540, :, 2] > 200) & (sharp[:540, :, 0] < 90))
    (y, x), (y2, x2) = yellow.min(0), yellow.max(0)
    _, ((_, close),) = use(folder, ("zoom", {"video": name, "seconds": 5, "x": int(x), "y": int(y),
                                             "width": int(x2 - x), "height": int(y2 - y)}))
    picture = next(p for p in close if not isinstance(p, str))
    assert picture[..., 2].mean() > 190 and picture[..., 0].mean() < 60  # nothing but the mark


def test_video_mode_is_connected_on_its_own(capsys):
    config = json.loads(mcp_config(None, False, video=True))["mcpServers"]
    assert list(config) == ["changeview-video"] and config["changeview-video"]["args"][-1] == "--video"
    assert main(["mcp-config", "--video", "--web"]) == 1 and "mode of its own" in capsys.readouterr().err


def test_another_video_on_the_same_page_address_is_a_new_one(folder, pretend):  # noqa: F811
    """Every YouTube video has the address /watch, and the next one got the answers of the last (found 31 December 2026)."""
    pretend.length, pretend.video = 200, video_answer
    tab, port = pretend.tabs[0], {"browser_port": options(pretend).get("browser_port", 9222)}

    def go_to(title, rest):
        tab.update(title=title, url="https://www.youtube.com/watch" + rest)
    go_to("First talk", "?v=aaa")
    server = build_video_server([str(folder)], sessions=str(folder.parent / "sessions"), **port)

    async def ask():
        async with Client(server) as client:
            names = []
            for title, rest in (("First talk", "?v=aaa"), ("First talk", "?v=aaa&t=95s"), ("First talk", "?v=bbb"), ("Second talk", "?v=bbb&list=x"), ("First talk", "?v=aaa")):
                go_to(title, rest)
                reply = await client.call_tool("open_video", {})
                names.append(reply.content[0].text.split("\n")[0])
            return names
    first, later, other, still, back = asyncio.run(ask())
    assert first.startswith("Name of this video: ") and first == later == back
    assert other != first and still == other


def test_pictures_of_the_next_video_are_not_mixed_in(folder, pretend):  # noqa: F811
    """The tab can go to another video while the first is still being read (found 31 December 2026)."""
    tab, port = pretend.tabs[0], {"browser_port": options(pretend).get("browser_port", 9222)}
    tab.update(title="First talk", url="https://www.youtube.com/watch?v=aaa")

    def moves_on(t):
        if t > 100:
            tab.update(url="https://www.youtube.com/watch?v=bbb")
        return video_answer(t)
    pretend.length, pretend.video = 200, moves_on
    _, ((failed, first),) = use(folder, ("open_video", {}), **port)
    assert not failed
    name = first[0].split("\n")[0].split(": ")[1]
    place = folder.parent / "sessions" / name
    for _ in range(150):
        if (place / "session.json").exists():
            break
        time.sleep(0.1)
    assert "another page or video" in (place / "session.json").read_text(encoding="utf-8")
    assert pretend.restored == []               # the other video is left alone
