"""Talks to the MCP server through a real MCP client."""

import asyncio
import base64

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import mcp_server
from changeview.cli import mcp_config
from changeview.mcp_server import build_server
from changeview.digest import Digest

from test_changeview import screen


@pytest.fixture
def folder(tmp_path):
    files = tmp_path / "files"
    (files / "steps").mkdir(parents=True)
    cv2.imwrite(str(files / "before.png"), screen("741"))
    cv2.imwrite(str(files / "after.png"), screen("749"))
    cv2.imwrite(str(files / "steps" / "1.png"), screen("741"))
    cv2.imwrite(str(files / "steps" / "2.png"), screen("749"))
    cv2.imwrite(str(tmp_path / "private.png"), screen())
    return files


def run(folder, *calls, **options):
    """Call tools one after another. Returns [(is_error, [text or picture, ...]), ...]"""
    server = build_server([str(folder)], sessions=str(folder.parent / "sessions"), **options)

    async def go():
        results = []
        async with Client(server) as client:
            for name, given in calls:
                reply = await client.call_tool(name, given)
                parts = [c.text if c.type == "text" else
                         cv2.imdecode(np.frombuffer(base64.b64decode(c.data), np.uint8), cv2.IMREAD_COLOR)
                         for c in reply.content]
                results.append((bool(reply.is_error), parts))
        return results
    return asyncio.run(go())


def tool_names(folder, **options):
    async def go():
        async with Client(build_server([str(folder)], **options)) as client:
            return {t.name for t in (await client.list_tools()).tools}
    return asyncio.run(go())


def test_view_screenshot_sizes(folder):
    small, full, packed = run(
        folder, ("view_screenshot", {"path": "before.png"}),
        ("view_screenshot", {"path": "before.png", "detail": "full"}),
        ("view_screenshot", {"path": "before.png", "detail": "compact"}))
    assert small[1][1].shape[:2] == (540, 960)
    assert full[1][1].shape[:2] == (1080, 1920)
    assert "Background" in packed[1][0] and packed[1][1].size < small[1][1].size


def test_what_changed_shows_only_the_difference(folder):
    changed, same = run(folder, ("what_changed", {"before": "before.png", "after": "after.png"}),
                        ("what_changed", {"before": "before.png", "after": "before.png"}))
    pictures = [p for p in changed[1] if not isinstance(p, str)]
    assert len(pictures) == 1 and pictures[0].shape[1] < 400
    assert same[1] == ["The two screenshots look the same."]


@pytest.mark.parametrize("path", ["../private.png", "/etc/passwd", "~/secret.png"])
def test_files_outside_the_allowed_folders_are_refused(folder, path):
    (failed, parts), = run(folder, ("view_screenshot", {"path": path}))
    assert failed and "outside the folders" in parts[0]


def test_links_cannot_be_used_to_escape(folder):
    try:
        (folder / "link.png").symlink_to(folder.parent / "private.png")
    except OSError:
        pytest.skip("links are not allowed on this computer")
    (failed, _), = run(folder, ("view_screenshot", {"path": "link.png"}))
    assert failed


def test_recording_from_open_to_zoom(folder):
    (_, opened), = run(folder, ("open_recording", {"path": "steps"}))
    name = opened[0].splitlines()[0].split(": ")[1]
    watched, part, zoomed, again = run(
        folder, ("watch_recording", {"recording": name}),
        ("watch_recording", {"recording": name, "continue_after": 1}),
        ("zoom", {"source": name, "seconds": 1, "x": 440, "y": 110, "width": 80, "height": 40}),
        ("open_recording", {"path": "steps"}))
    assert sum(not isinstance(p, str) for p in watched[1]) == 3        # whole screen, one crop, closing picture
    assert sum(not isinstance(p, str) for p in part[1]) == 2
    truth = cv2.resize(screen("749")[220:300, 880:1040], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    assert np.array_equal(zoomed[1][1], truth)
    assert name in again[1][0]                                         # finished work is reused


def test_several_moments_in_one_zoom_and_loose_values(folder):
    (_, parts), = run(folder, ("open_recording", {"path": "steps"}))
    name = parts[0].split("name: ")[1].split("\n")[0]
    many, whole, none, brief = run(
        folder, ("zoom", {"source": name, "seconds": [0, "0:01", 2], "x": 440, "y": 110, "width": 80, "height": 40}),
        ("zoom", {"source": name, "seconds": 1}), ("zoom", {"source": name, "seconds": []}),
        ("whole_recording", {"recording": name, "part": True}))
    assert "at 3 moments" in many[1][0] and many[1][1].shape == (180, 960, 3)       # 320 x 160 and a label, 3 times
    assert whole[1][1].shape == (1080, 1920, 3) and "width" not in whole[1][0]
    assert none[0] and not brief[0]


def test_many_things_are_looked_up_in_one_call(folder):
    (_, opened), = run(folder, ("open_recording", {"path": "steps"}))
    name = opened[0].split("\n")[0].split(": ")[1]
    both, nothing, loose = run(
        folder, ("look_closer", {"recording": name, "see": [0], "find": ["nothing0", "Item number", "list"]}),
        ("look_closer", {"recording": name}),
        ("look_closer", {"recording": name, "see": "0:00-0:01 and [1], soon"}))
    failed, parts = both
    texts, pictures = [p for p in parts if isinstance(p, str)], [p for p in parts if not isinstance(p, str)]
    assert not failed and len(pictures) == 2                   # one sharp screen for both things found, and the moment
    assert pictures[0].shape[:2] == (450, 800) and "Item number, list" in texts[4]
    assert "not said, and not read" in texts[0] and "on screen: Item number" in texts[1]
    assert "Now answer" in texts[-1]
    assert nothing[0] and not loose[0]                         # times written loosely are understood


def test_a_second_closer_look_and_a_zoom_always_work(folder):
    (_, opened), = run(folder, ("open_recording", {"path": "steps"}))
    name = opened[0].split("\n")[0].split(": ")[1]
    given = {"recording": name, "see": [0]}
    first, second, zoomed = run(folder, ("look_closer", given), ("look_closer", given), ("zoom", {"source": name}))
    assert "you can look again" in first[1][-1]
    assert len(first[1]) == len(second[1]) == len(zoomed[1]) == 3


def test_times_and_words_written_as_one_text_are_understood(folder):
    (_, opened), = run(folder, ("open_recording", {"path": "steps"}))
    name = opened[0].split("\n")[0].split(": ")[1]
    quoted, several, words = run(
        folder, ("zoom", {"source": name, "seconds": '"0:01"'}), ("zoom", {"source": name, "seconds": "[0:00, 0:01]"}),
        ("look_closer", {"recording": name, "find": "nothing, Item", "see": "[0, 1]"}))
    assert not quoted[0] and "at 2 moments" in several[1][0]
    assert not words[0] and '"nothing": not said' in "\n".join(p for p in words[1] if isinstance(p, str))


def test_a_whole_recording_is_one_answer_or_parts_for_one_round(folder, monkeypatch):
    text = "".join(f"[{n}:00] {'said ' * 2000}\nON SCREEN: shown {n}\n" for n in range(10))
    monkeypatch.setattr(mcp_server, "digest", lambda *given: Digest(text, 20000, 100, False, 0, 4.0))
    (_, parts), = run(folder, ("open_recording", {"path": "steps"}))
    name = parts[0].split("name: ")[1].split("\n")[0]
    whole, first, last = run(folder, ("whole_recording", {"recording": name}),
                             ("whole_recording", {"recording": name, "part": 1}),
                             ("whole_recording", {"recording": name, "part": 3}))
    assert len(whole[1]) == 1 and text in whole[1][0] and "use look_closer, with ONE call" in whole[1][0]
    assert len(whole[1][0]) < 500_000 and len(first[1][0]) < 50_000        # what Claude Code shows without a file
    assert "part=2, 3: send all of these calls together" in first[1][0]
    assert "shown 9" in last[1][0] and "use look_closer, with ONE call" in last[1][0]


def test_the_whole_recording_tool_asks_for_room(folder):
    async def go():
        async with Client(build_server([str(folder)])) as client:
            return {t.name: t.meta for t in (await client.list_tools()).tools}
    assert asyncio.run(go())["whole_recording"] == {"anthropic/maxResultSizeChars": 500_000}


def test_long_recordings_continue_in_the_background(folder, monkeypatch):
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 0)
    first, = run(folder, ("open_recording", {"path": "steps"}))
    assert not first[0] and ("Still working" in first[1][0] or "Recording name" in first[1][0])


@pytest.mark.parametrize("name", ["../files", "nothing-here", ""])
def test_unknown_recordings_are_refused(folder, name):
    (failed, parts), = run(folder, ("watch_recording", {"recording": name}))
    assert failed and "open_recording first" in parts[0]


def test_the_screen_is_off_limits_unless_allowed(folder, monkeypatch):
    monkeypatch.setattr(mcp_server, "grab_screen", lambda monitor: pytest.fail("looked at the screen"))
    assert "look_at_screen" not in tool_names(folder)
    assert "look_at_screen" in tool_names(folder, allow_screen=True)
    (failed, _), = run(folder, ("zoom", {"source": "screen", "x": 0, "y": 0, "width": 9, "height": 9}))
    assert failed


def test_live_screen_sends_only_changes(folder, monkeypatch):
    shots = iter([screen("741"), screen("741"), screen("749"), screen("749")])
    monkeypatch.setattr(mcp_server, "grab_screen", lambda monitor: next(shots))
    look = ("look_at_screen", {})
    first, second, third, fourth = run(folder, look, look, look, ("look_at_screen", {"start_over": True}),
                                       allow_screen=True)
    assert first[1][1].shape[:2] == (540, 960)
    assert second[1] == [mcp_server.UNCHANGED]
    assert third[1][1].shape[1] < 400
    assert fourth[1][1].shape[:2] == (540, 960)


def test_connection_settings_are_valid(folder):
    import json
    settings = json.loads(mcp_config([str(folder)], True))["mcpServers"]["changeview"]
    assert settings["args"][:4] == ["-P", "-m", "changeview", "mcp"]
    assert str(folder.resolve()) in settings["args"] and "--allow-screen" in settings["args"]


def test_a_zoom_gives_the_words_read_there_or_says_where_they_are(folder, monkeypatch):
    from changeview.digest import Line
    (_, opened), = run(folder, ("open_recording", {"path": "steps"}))
    name = opened[0].split("\n")[0].split(": ")[1]
    read = [Line(0.0, "small note", 600, 400, 20, ["small", "note"], 100)]          # at its place in the original
    monkeypatch.setattr(mcp_server, "sorted_backup", lambda path, finished: ([], read, [0.0], read))
    scale = mcp_server.Session.load(folder.parent / "sessions" / name).scale
    on, off = run(folder, ("zoom", {"source": name, "x": 640 / scale, "y": 400 / scale, "width": 60, "height": 30}),
                  ("zoom", {"source": name, "x": 0, "y": 0, "width": 60, "height": 30}))
    assert "read here: small note" in on[1][-1]
    assert "No words were read in this area" in off[1][-1] and f"small note (x={600 / scale:.0f}, y=" in off[1][-1]
