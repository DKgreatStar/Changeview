"""The browser-tab link: first against a pretend browser, then against a real one when there is one."""

import base64
import functools
import hashlib
import http.server
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")

from changeview import browser, mcp_server
from changeview.cli import mcp_config
from changeview.config import Config
from changeview.frames import screenshot_at, timed_name

from test_changeview import screen
from test_mcp import folder, run, tool_names  # noqa: F401  (folder is a fixture)


def as_text(image):
    return base64.b64encode(cv2.imencode(".png", image)[1].tobytes()).decode()


class PretendBrowser:
    """Answers like a browser's debugging port. Tests choose the tabs and the answers."""

    def __init__(self):
        self.tabs = [{"id": "AAAA1111BBBB", "type": "page", "title": "Orders &amp; more",
                      "url": "https://shop.test/orders?token=secret"}]
        self.pictures = [screen("741")]
        self.video = None                      # function(time) -> answer of the page script
        self.asked, self.restored, self.looked = [], [], []
        self.pressed, self.skips, self.skip_button = [], 0, None
        self.silent = False
        self.length, self.page, self.unopened, self.not_yet = 7200, "", "", 0
        self.lines = ""                        # what the transcript's own rows say
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(link,), daemon=True).start()

    def _talk(self, link):
        try:
            stream = link.makefile("rb")
            first = stream.readline().decode()
            headers = {}
            while (line := stream.readline().decode().strip()):
                name, value = line.split(":", 1)
                headers[name.lower()] = value.strip()
            if "/json/list" in first:
                body = json.dumps(self.tabs).encode()
                link.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
                link.close()
                return
            proof = base64.b64encode(hashlib.sha1(
                (headers["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            link.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: " + proof + b"\r\n\r\n")
            while True:
                size = stream.read(2)[1] & 0x7F
                if size == 126:
                    size, = struct.unpack(">H", stream.read(2))
                mask, data = stream.read(4), stream.read(size)
                asked = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
                self.asked.append(asked["method"])
                if self.silent:
                    continue
                # News nobody asked for, and an answer split over two pieces, must both be handled
                self._send(link, json.dumps({"method": "Page.news"}).encode())
                answer = json.dumps({"id": asked["id"], "result": self._answer(asked)}).encode()
                self._send(link, answer[:50], kind=1, last=False)
                self._send(link, answer[50:], kind=0)
        except (OSError, IndexError):
            link.close()

    @staticmethod
    def _send(link, data, kind=1, last=True):
        size = len(data)
        head = bytes([(0x80 if last else 0) | kind])
        head += bytes([size]) if size < 126 else \
            bytes([126]) + struct.pack(">H", size) if size < 65536 else bytes([127]) + struct.pack(">Q", size)
        link.sendall(head + data)

    def _answer(self, asked):
        if asked["method"] == "Page.captureScreenshot":
            picture = self.pictures.pop(0) if len(self.pictures) > 1 else self.pictures[0]
            return {"data": as_text(picture)}
        if asked["method"] == "Input.dispatchMouseEvent":
            self.pressed.append((asked["params"]["type"], asked["params"]["x"], asked["params"]["y"]))
            return {}
        if asked["method"] in ("Emulation.setFocusEmulationEnabled", "Page.startScreencast", "Page.stopScreencast"):
            return {}
        script = asked["params"]["expression"]
        if script == browser.VIDEO_STATE:
            return {"result": {"value": {"at": 12.5, "paused": False, "duration": self.length}
                               if self.video else None}}
        if script == browser.ADVERT_SKIP:
            self.skips += 1
            return {"result": {"value": self.skip_button}}
        if script == browser.ADVERT_GO:
            self.advert_goes = True
            return {"result": {"value": False}}
        if script == browser.SHOW_TRANSCRIPT:
            if self.not_yet:
                self.not_yet -= 1
                return {"result": {"value": None}}
            self.page, opened, self.unopened = self.unopened or self.page, bool(self.unopened), ""
            return {"result": {"value": opened}}
        if script == browser.TRANSCRIPT_LINES:
            return {"result": {"value": self.lines}}
        if "innerText" in script:
            return {"result": {"value": self.page}}
        if script.startswith(browser.VIDEO_RESTORE):
            self.restored.append(script[len(browser.VIDEO_RESTORE):])
            return {"result": {}}
        self.looked.append(script[len(browser.VIDEO_LOOK) + 1:])
        if script == "location.origin":
            return {"result": {"value": "https://shop.test"}}
        return {"result": {"value": self.video(float(script[len(browser.VIDEO_LOOK) + 1:].split(",")[0]))}}


@pytest.fixture
def pretend(monkeypatch):
    monkeypatch.setattr(mcp_server, "LOW_DISK", 0)      # the tests must not depend on how full this computer is
    monkeypatch.setattr(mcp_server, "FULL_DISK", 0)
    made = PretendBrowser()
    yield made
    made.server.close()


def options(pretend):
    return {"allow_browser": True, "browser_port": pretend.port}


# ---- choosing a tab ------------------------------------------------------
def test_tabs_are_off_limits_unless_allowed(folder):
    names = tool_names(folder)
    assert not names & {"list_tabs", "look_at_tab", "record_tab"}
    assert {"list_tabs", "look_at_tab", "record_tab"} <= tool_names(folder, allow_browser=True)
    (failed, _), = run(folder, ("zoom", {"source": "tab", "x": 0, "y": 0, "width": 9, "height": 9}))
    assert failed


def test_only_web_pages_are_listed_and_private_parts_are_left_out(folder, pretend):
    pretend.tabs += [
        {"id": "CCCC", "type": "page", "title": "Settings", "url": "chrome://settings"},
        {"id": "DDDD", "type": "page", "title": "File", "url": "file:///C:/private.txt"},
        {"id": "FFFF", "type": "page", "title": "Mine", "url": "http://me:pass@localhost:3000/app#x"},
        {"id": "EEEE", "type": "service_worker", "title": "Worker", "url": "https://shop.test/w.js"},
        {"id": "../../FF", "type": "page", "title": "Odd", "url": "https://shop.test/"}]
    (failed, parts), = run(folder, ("list_tabs", {}), **options(pretend))
    assert not failed and parts == ["AAAA1111  Orders & more  https://shop.test/orders\n"
                                    "FFFF  Mine  http://localhost:3000/app"], parts


def test_an_unclear_choice_is_not_guessed(folder, pretend):
    pretend.tabs.append({"id": "CCCC2222DDDD", "type": "page", "title": "Orders old",
                         "url": "https://shop.test/old"})
    none, both, wrong, right = run(
        folder, ("look_at_tab", {}), ("look_at_tab", {"tab": "orders"}),
        ("look_at_tab", {"tab": "bank"}), ("look_at_tab", {"tab": "CCCC2222"}), **options(pretend))
    assert none[0] and both[0] and "More than one" in both[1][0] and "CCCC2222" in both[1][0]
    assert wrong[0] and "No tab fits" in wrong[1][0]
    assert not right[0]


def test_no_browser_gives_useful_help(folder):
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    (failed, parts), = run(folder, ("look_at_tab", {}), allow_browser=True, browser_port=port)
    assert failed and "changeview browser" in parts[0]


# ---- looking -------------------------------------------------------------
def test_a_tab_sends_only_changes(folder, pretend):
    pretend.pictures = [screen("741"), screen("741"), screen("749")]
    look = ("look_at_tab", {})
    early, first, second, third, close = run(
        folder, ("zoom", {"source": "tab", "x": 0, "y": 0, "width": 9, "height": 9}), look, look, look,
        ("zoom", {"source": "tab", "x": 0, "y": 0, "width": 200, "height": 100}), **options(pretend))
    assert early[0] and "look_at_tab first" in early[1][0]
    assert first[1][1].shape[:2] == (540, 960)
    assert second[1] == [mcp_server.UNCHANGED]
    assert third[1][1].shape[1] < 400
    assert np.array_equal(close[1][1], screen("749")[:200, :400])      # original quality
    assert set(pretend.asked) == {"Page.captureScreenshot", "Runtime.evaluate"}      # it only looked, and asked which website this is


def test_a_silent_tab_does_not_hang(pretend):
    pretend.silent = True
    with browser.TabLink(browser.find_tab("", pretend.port), pretend.port) as link:
        began = time.monotonic()
        with pytest.raises(browser.BrowserProblem, match="did not answer"):
            link.call("Page.captureScreenshot", 0.5)
        assert time.monotonic() - began < 3


# ---- recording -----------------------------------------------------------
def test_record_tab_live(folder, pretend):
    pretend.pictures = [screen("741"), screen("741"), screen("749")]
    (failed, parts), = run(folder, ("record_tab", {"seconds": 1.5, "every": 0.5}), **options(pretend))
    assert not failed and "4 looks" in parts[0]
    name = parts[0].split("Recording name: ")[1].split("\n")[0]
    watched, = run(folder, ("watch_recording", {"recording": name}), **options(pretend))
    pictures = [p for p in watched[1] if not isinstance(p, str)]
    assert pictures[0].shape[:2] == (540, 960) and any(p.shape[1] < 400 for p in pictures[1:])


def video_answer(t):
    if t > 7200:
        return {"problem": "end", "duration": 7200}
    return {"data": as_text(screen("741" if t < 4000 else "749")), "sharp": 1920}


def test_record_video_moments(folder, pretend):
    pretend.video = video_answer
    (failed, parts), = run(folder, ("record_tab", {"video_times": [4500, 60, 60, 3599.5]}), **options(pretend))
    assert not failed and "3 looks up to 1:15:00.0" in parts[0]
    assert pretend.restored == ["(12.5, false)"]                       # put back, and playing again
    name = parts[0].split("Recording name: ")[1].split("\n")[0]
    area = {"source": name, "x": 0, "y": 0, "width": 960, "height": 540}
    before, after = run(folder, ("zoom", {**area, "seconds": 3700}), ("zoom", {**area, "seconds": 4500}),
                        **options(pretend))
    for given, truth in ((before, "741"), (after, "749")):             # the moment, not the file number
        assert np.abs(given[1][1].astype(int) - screen(truth)).mean() < 2


def test_hidden_tabs_are_woken_without_popping_up(folder, pretend):
    (failed, _), = run(folder, ("record_tab", {"seconds": 1, "every": 1}), **options(pretend))
    assert not failed and pretend.asked[0] == "Emulation.setFocusEmulationEnabled"
    assert "Page.bringToFront" not in pretend.asked


def test_adverts_without_a_skip_button_are_waited_for(folder, pretend):
    answers = iter([{"problem": "advert"}, {"problem": "advert"}])
    pretend.video = lambda t: next(answers, None) or video_answer(t)
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert not failed and "1 looks" in parts[0] and pretend.skips == 2 and not pretend.pressed


def test_an_advert_is_skipped_when_the_site_offers_it(folder, pretend):
    pretend.skip_button = {"x": 700, "y": 400}
    pretend.video = lambda t: video_answer(t) if pretend.pressed else {"problem": "advert"}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert not failed and "1 looks" in parts[0]
    assert pretend.pressed == [(kind, 700, 400) for kind in ("mouseMoved", "mousePressed", "mouseReleased")]


def test_the_ai_is_told_about_an_advert(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 5)          # the text reader of Windows starts first
    pretend.video = lambda t: {"problem": "advert"}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert not failed and "0 looks so far. Waiting for an advert" in parts[0]


@pytest.mark.parametrize("refusals, copying", [(2, True), (10**9, True), (10**9, False)])
def test_a_finished_recording_is_never_thrown_away(tmp_path, monkeypatch, refusals, copying):
    """Windows refuses to rename a folder while a virus scanner reads a file in it."""
    left, rename = [refusals], Path.replace

    def refuse(self, target):
        left[0] -= 1
        if left[0] >= 0:
            raise PermissionError(5, "Access is denied")
        return rename(self, target)

    def full(*_, **__):
        raise OSError("No space left")
    monkeypatch.setattr(Path, "replace", refuse)
    monkeypatch.setattr(mcp_server, "RENAME_SECONDS", 5 if refusals == 2 else 0.6)
    if not copying:
        monkeypatch.setattr(mcp_server.shutil, "copytree", full)

    def take(folder, job):
        (folder / "backup").mkdir(parents=True)
        (folder / "backup" / "look.jpg").write_text("picture")
        (folder / "session.json").write_text("{}")
    recordings = mcp_server.Recordings(tmp_path, Config())
    name = recordings.record("A video", take)
    if copying:
        assert (recordings.load(name) / "backup" / "look.jpg").read_text() == "picture"
        assert not list(tmp_path.glob(".*"))
    else:
        with pytest.raises(mcp_server.ToolError, match="complete and was kept in"):
            recordings.load(name)
        kept = tmp_path / f".{name}.unfinished"
        os.utime(kept, (time.time() - 200_000,) * 2)
        recordings.record("Another", take)     # the usual clean-up leaves it alone too
        assert (kept / "backup" / "look.jpg").exists()


@pytest.mark.parametrize("closed", [False, True])
def test_a_recording_carries_on_after_the_computer_slept(folder, pretend, monkeypatch, closed):
    monkeypatch.setattr(browser, "RECONNECTS", 3)
    cuts, slept, real = [], [0], time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: real() + slept[0])

    def video(t):
        if t == 60 and len(cuts) < 3:          # waking up can cut the connection more than once
            cuts.append(t)
            slept[0] += 1300                   # the clock goes on while the computer sleeps
            if closed:
                pretend.server.close()         # really gone, so what was captured is kept
            raise OSError("asleep")
        return video_answer(t)
    pretend.video = video
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5, 60, 90]}), **options(pretend))
    assert not failed and cuts == [60] * (1 if closed else 3)
    assert ("1 looks" if closed else "3 looks") in parts[0], parts[0]
    assert ("Stopped before 1:00.0: The tab was closed." in parts[0]) == closed, parts[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_computer_is_kept_awake_only_while_recording():
    before = mcp_server.ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    ask = mcp_server.ctypes.windll.kernel32.SetThreadExecutionState
    with mcp_server.stay_awake():
        assert ask(0x80000003) & 3 == 3        # it answers with what was asked for until now
    assert ask(0x80000000) & 3 == 0 and before is not None


def test_the_video_gets_time_to_load_after_a_long_advert(monkeypatch):
    clock, state = [0.0], {"at": 0, "paused": False}
    monkeypatch.setattr(mcp_server.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(mcp_server.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))

    class Link:
        def video_state(self):
            if clock[0] < 700:
                return {**state, "advert": True, "duration": 700}
            return {**state, "advert": False, "duration": 0 if clock[0] < 705 else 9630}

        def skip_advert(self):
            return False
    assert mcp_server.video_length(Link(), {}) == 9630
    Link.video_state = lambda self: {**state, "advert": False, "duration": 0}
    with pytest.raises(browser.BrowserProblem, match="length of the video is unknown"):
        mcp_server.video_length(Link(), {})


def test_video_that_changes_quality_keeps_its_size(folder, pretend):
    pretend.video = video_answer
    run(folder, ("record_tab", {"video_times": [5, 60]}), **options(pretend))
    assert [s.split(", ", 1)[1] for s in pretend.looked] == ["0, 0, false)", "1920, 1080, true)"]


def test_an_endless_advert_gives_up(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "ADVERT_SECONDS", 0)
    pretend.video = lambda t: {"problem": "advert"}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert failed and "advert" in parts[0]


@pytest.mark.parametrize("problem, words", [("protected", "copy-protected"), ("late", "did not load")])
def test_videos_that_cannot_be_read(folder, pretend, problem, words):
    pretend.video = lambda t: {"problem": problem}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert failed and words in parts[0]
    assert not [p for p in (folder.parent / "sessions").iterdir()]     # nothing half finished is left


def test_one_slow_moment_does_not_end_the_recording(folder, pretend):
    hiccups = iter([{"problem": "late"}] * 2)
    pretend.video = lambda t: next(hiccups, None) or (video_answer(t) if t != 60 else {"problem": "late"})
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5, 60, 90]}), **options(pretend))
    assert not failed and "2 looks up to 1:30.0" in parts[0] and "Not captured" in parts[0] and "1:00.0" in parts[0]


def test_one_unanswered_moment_does_not_end_the_recording(folder, pretend, monkeypatch):
    real = mcp_server.browser.TabLink.video_look

    def slow(link, t, size):
        if t == 60:
            raise mcp_server.browser.NoAnswer("The tab did not answer in time.")
        return real(link, t, size)

    monkeypatch.setattr(mcp_server.browser.TabLink, "video_look", slow)
    pretend.video = video_answer
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5, 60, 90]}), **options(pretend))
    assert not failed and "2 looks up to 1:30.0" in parts[0]
    assert "Not captured" in parts[0] and "1:00.0" in parts[0] and "Stopped" not in parts[0]


def test_a_video_that_stops_loading_ends_the_recording(folder, pretend):
    pretend.video = lambda t: video_answer(t) if t < 60 else {"problem": "late"}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5, 60, 90, 120, 150]}), **options(pretend))
    assert not failed and "1 looks" in parts[0] and "Stopped early" in parts[0] and "2:30.0" not in parts[0]


def test_a_page_without_a_video(folder, pretend):
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert failed and "no video" in parts[0]


def test_times_after_the_end_keep_what_was_seen(folder, pretend):
    pretend.video = video_answer
    (failed, parts), = run(folder, ("record_tab", {"video_times": [60, 9000]}), **options(pretend))
    assert not failed and "1 looks" in parts[0] and "7200 seconds long" in parts[0]


def test_a_locked_video_falls_back_to_the_tab(folder, pretend):
    pretend.video = lambda t: {"problem": "locked"}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5, 6]}), **options(pretend))
    assert not failed and "2 looks" in parts[0] and "whole tab" in parts[0]


def test_low_quality_video_is_pointed_out(folder, pretend):
    pretend.video = lambda t: {**video_answer(t), "sharp": 640}
    (failed, parts), = run(folder, ("record_tab", {"video_times": [5]}), **options(pretend))
    assert not failed and "low quality" in parts[0]


@pytest.mark.parametrize("given", [{"video_times": []}, {"video_times": [-1]}, {"seconds": 600, "every": 0.5}])
def test_impossible_recordings_are_refused(folder, pretend, given):
    (failed, _), = run(folder, ("record_tab", given), **options(pretend))
    assert failed and not pretend.asked


def test_a_long_recording_continues_in_the_background(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 0)
    (failed, parts), = run(folder, ("record_tab", {"seconds": 1, "every": 1}), **options(pretend))
    assert not failed and "Still recording" in parts[0]


def test_recordings_that_were_cut_off_are_tidied_up(folder, pretend):
    sessions = folder.parent / "sessions"
    for name, age in (("old", 200_000), ("new", 60)):
        (sessions / f".{name}.unfinished").mkdir(parents=True)
        os.utime(sessions / f".{name}.unfinished", (time.time() - age,) * 2)
    run(folder, ("record_tab", {"seconds": 1, "every": 1}), **options(pretend))
    assert [p.name for p in sessions.glob(".*")] == [".new.unfinished"]


# ---- a whole video --------------------------------------------------------
TRANSCRIPT = "Intro\n0:00\nChapter list\n30:00\nEnd of list\n" + "".join(
    f"{t // 60}:{t % 60:02}\n{t // 60} minutes, {t % 60} seconds\nspoken words {t}\n" for t in range(0, 240, 10)) + "More videos\n"


def test_a_whole_video_gives_one_overview(folder, pretend):
    pretend.video, pretend.length, pretend.page = video_answer, 240, TRANSCRIPT
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True, "every": 20}), **options(pretend))
    assert not failed and "12 looks up to 4:00.0" in parts[0] and "Note: No speech" not in parts[0], parts
    assert pretend.restored == ["(12.5, false)"]
    name = parts[0].split("Recording name: ")[1].split("\n")[0]
    seen, found, watched = run(folder, ("whole_recording", {"recording": name}),
                               ("search_recording", {"recording": name, "words": "spoken 230"}),
                               ("watch_recording", {"recording": name, "start_seconds": 60, "end_seconds": 120}),
                               **options(pretend))
    text = " ".join(p for p in seen[1] if isinstance(p, str))
    assert len([p for p in seen[1] if not isinstance(p, str)]) == 1    # it never changes, so one picture is enough
    assert "spoken words 0" in text and "spoken words 230" in text and "More videos" not in text
    assert "3:50" in found[1][0]
    assert len([p for p in watched[1] if not isinstance(p, str)]) == 1 and "1:00.0" in watched[1][0]


def test_the_words_are_opened_when_the_site_hides_them(folder, pretend):
    pretend.video, pretend.length, pretend.unopened = video_answer, 240, TRANSCRIPT
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True, "every": 20}), **options(pretend))
    assert not failed and "Note: No speech" not in parts[0], parts
    name = parts[0].split("Recording name: ")[1].split("\n")[0]
    (_, seen), = run(folder, ("whole_recording", {"recording": name}), **options(pretend))
    assert "spoken words 230" in " ".join(p for p in seen if isinstance(p, str))


@pytest.mark.parametrize("wait", [8, 0])
def test_the_words_are_found_on_a_page_that_loads_slowly(folder, pretend, monkeypatch, wait):
    """The button came a moment later than the video. The words were then missed for the whole recording."""
    monkeypatch.setattr(mcp_server, "WORDS_WAIT", wait)
    pretend.video, pretend.length, pretend.unopened, pretend.not_yet = video_answer, 240, TRANSCRIPT, 1
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True, "every": 2}), **options(pretend))
    assert not failed, parts
    name = parts[0].split("Recording name: ")[1].split("\n")[0]
    for _ in range(60):
        (_, seen), = run(folder, ("whole_recording", {"recording": name}), **options(pretend))
        text = " ".join(p for p in seen if isinstance(p, str))
        if "spoken words 230" in text:
            break
        time.sleep(0.5)
    assert "spoken words 230" in text and "No speech" not in text


def test_a_missing_transcript_is_mentioned(folder, pretend):
    pretend.video, pretend.length = video_answer, 30
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert not failed and "Show transcript" in parts[0]


def test_a_nearly_full_drive_is_left_alone(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "LOW_DISK", 10 ** 18)
    pretend.video, pretend.length = video_answer, 30
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert failed and "less than 1 GB free" in parts[0]


def finished(folder, seconds=40):
    """The recording once it has ended: the tool answers long before that."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        done = [p for p in (folder.parent / "sessions").glob("*/session.json") if not p.parent.name.startswith(".")]
        if done:
            return json.loads(done[0].read_text(encoding="utf-8")), len(list(done[0].parent.glob("backup/original/look-*")))
        time.sleep(0.2)
    raise AssertionError("the recording did not end")


def test_a_silent_minute_does_not_end_a_whole_video(folder, pretend, monkeypatch):
    real, silent = mcp_server.browser.TabLink.video_look, iter(range(5))

    def busy(link, t, size):
        if t > 60 and next(silent, None) is not None:
            raise mcp_server.browser.NoAnswer("The tab did not answer in time.")
        return real(link, t, size)

    monkeypatch.setattr(mcp_server.browser.TabLink, "video_look", busy)
    monkeypatch.setattr(mcp_server, "RESTS", (0.1, 0.1))
    pretend.video, pretend.length, pretend.page = video_answer, 240, TRANSCRIPT
    run(folder, ("record_tab", {"whole_video": True, "every": 20}), **options(pretend))
    session, _ = finished(folder)
    assert next(silent, None) is None and session["frames_examined"] == 12, session
    assert not [w for w in session["warnings"] if "Stopped" in w or "Not captured" in w], session["warnings"]


def test_a_whole_video_that_never_answers_again_ends(folder, pretend, monkeypatch):
    real = mcp_server.browser.TabLink.video_look

    def gone(link, t, size):
        if t > 60:
            raise mcp_server.browser.NoAnswer("The tab did not answer in time.")
        return real(link, t, size)

    monkeypatch.setattr(mcp_server.browser.TabLink, "video_look", gone)
    monkeypatch.setattr(mcp_server, "RESTS", (0.1, 0.1))
    pretend.video, pretend.length, pretend.page = video_answer, 240, TRANSCRIPT
    run(folder, ("record_tab", {"whole_video": True, "every": 20}), **options(pretend))
    session, _ = finished(folder)
    assert [w for w in session["warnings"] if "Stopped early" in w and "moments were seen" in w], session["warnings"]


def test_a_live_stream_has_no_whole(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "ADVERT_SECONDS", 1)
    pretend.video, pretend.length = video_answer, 0
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert failed and "live stream" in parts[0]


def test_chapter_lists_are_not_speech():
    assert browser.find_transcript("0:00\nIntro\n5:00\nPart\n" * 3) == []
    said = browser.find_transcript(TRANSCRIPT)
    assert said[0] == (0.0, "spoken words 0") and said[-1] == (230.0, "spoken words 230") and len(said) == 24


# ---- small parts ---------------------------------------------------------
def test_screenshots_with_times_in_their_names(tmp_path):
    for t in (0, 60, 4500.25):
        cv2.imwrite(str(tmp_path / timed_name(t)), screen())
    assert [screenshot_at(tmp_path, t).name for t in (0, 59.9, 60, 4500.25, 9999)] == \
        [timed_name(t) for t in (0, 0, 60, 4500.25, 4500.25)]


def test_connection_settings_for_the_browser():
    args = json.loads(mcp_config(None, False, True, 9333))["mcpServers"]["changeview"]["args"]
    assert args[4:] == ["--allow-browser", "--browser-port", "9333"]


def test_only_web_addresses_are_opened():
    with pytest.raises(ValueError):
        browser.open_browser("file:///C:/private.txt")


def test_a_browser_that_never_answers_gives_up(monkeypatch, tmp_path):
    monkeypatch.setattr(browser, "START_SECONDS", 1)
    monkeypatch.setattr(browser, "find_browser", lambda: sys.executable)     # it quits at once
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    began = time.monotonic()
    with pytest.raises(RuntimeError, match="did not answer"):
        browser.open_browser("", port, tmp_path / "profile")
    assert time.monotonic() - began < 10


# ---- a real browser, hidden, with an empty profile -----------------------
PAGE = """<title>Test shop</title><body style="margin:0;background:#fff;font:40px Arial">
<div style="padding:30px">Order total <b id=n>741</b></div><video id=v muted width=640></video><script>
fetch('clip.webm').then(r => r.blob()).then(b => { v.src = URL.createObjectURL(b); document.title = 'Shop ready'; });
</script>"""


@pytest.fixture
def real(tmp_path):
    if not browser.find_browser():
        pytest.skip("no Chrome, Edge or Chromium here")
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(PAGE, encoding="utf-8")
    clip = cv2.VideoWriter(str(site / "clip.webm"), cv2.VideoWriter_fourcc(*"VP80"), 10, (640, 360))
    if not clip.isOpened():
        pytest.skip("this OpenCV cannot make a test video")
    for i in range(100):                       # the picture gets lighter, so its shade tells the time
        clip.write(np.full((360, 640, 3), 20 + i * 2, np.uint8))
    clip.release()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    program = browser.open_browser(f"http://127.0.0.1:{web.server_port}/", port, tmp_path / "profile",
                                   ("--headless=new", "--window-size=1280,800"))
    try:
        for _ in range(100):
            if any(t.title == "Shop ready" for t in browser.list_tabs(port)):
                break
            time.sleep(0.1)
        yield port
    finally:
        try:
            with browser.TabLink(browser.list_tabs(port)[0], port) as link:
                link.call("Browser.close", 5)
        except (browser.BrowserProblem, IndexError):
            pass                               # closing also ends the connection
        try:
            program.wait(20)
        except subprocess.TimeoutExpired:
            program.kill()
            program.wait(20)
        web.shutdown()


def test_with_a_real_browser(folder, real):
    allowed = {"allow_browser": True, "browser_port": real}
    first, second, made = run(folder, ("look_at_tab", {}), ("look_at_tab", {}),
                              ("record_tab", {"tab": "shop", "video_times": [2, 8]}), **allowed)
    assert not first[0] and first[1][1].shape[1] == 960
    assert second[1] == [mcp_server.UNCHANGED]
    assert not made[0] and "2 looks" in made[1][0], made
    name = made[1][0].split("Recording name: ")[1].split("\n")[0]
    area = {"source": name, "x": 0, "y": 0, "width": 960, "height": 540}
    for t, (failed, parts) in zip((2, 8), run(folder, *(("zoom", {**area, "seconds": t}) for t in (2, 8)),
                                              **allowed)):
        assert not failed and abs(parts[1].mean() - (20 + t * 20)) < 12


def test_the_length_of_the_next_video_does_not_spoil_a_transcript():
    """On YouTube the list of other videos comes right after it (found 29 December 2026)."""
    said = "\n".join(f"{k * 7 // 60}:{k * 7 % 60:02}\n{k * 7} seconds\nsentence {k}" for k in range(30))
    page = said + "\n1:04:19\nAnother video\n12:19\nYet another\n"
    found = browser.find_transcript(page, 291)
    assert len(found) == 30 and found[-1] == (203.0, "sentence 29")
    assert browser.find_transcript(page) == found      # also while an advert hides the length


def test_only_a_skip_button_that_can_be_pressed_is_pressed(real, monkeypatch):
    with browser.TabLink(browser.list_tabs(real)[0], real) as link:
        link.wake()
        assert not link.skip_advert()
        link._run("""document.body.insertAdjacentHTML('beforeend', `<div class="ad-showing"><button id=buy
            style="position:fixed;left:20px;top:500px">Buy</button><button id=skip class="ytp-skip-ad-button"
            style="position:fixed;left:200px;top:500px;width:120px;height:40px;display:none">Skip</button></div>`);
            window.got = []; onclick = e => got.push(e.target.id + e.isTrusted)""")
        assert not link.skip_advert() and link._run("got.join()") == ""      # not offered yet
        link._run("skip.style.display = 'block'")
        assert not link.skip_advert() and link._run("got.join()") == ""      # a button that looks the same, on another site
        here = browser.ADVERT_SKIP.replace(r"(^|\.)youtube\.com$", ".*")       # from here on this page counts as the video site
        assert here != browser.ADVERT_SKIP
        monkeypatch.setattr(browser, "ADVERT_SKIP", here)
        assert link.skip_advert() and link._run("got.join()") == "skiptrue"
        link._run("document.querySelector('.ad-showing').className = ''")     # the advert is over
        assert not link.skip_advert()


def test_words_can_be_read_before_the_length_is_known():
    said = [(4.0 * n, f"line {n}") for n in range(40)]
    page = "\n".join(f"{int(t) // 60}:{int(t) % 60:02}\n{words}" for t, words in said)
    below = "\n12:33\nAnother video\n48:10\nA third video\n3:20\nA fourth"
    assert browser.find_transcript(page + below) == said == browser.find_transcript(page + below, 170)
    quiet = page + "\n6:00\nafter a long silence\n" + "\n".join(f"6:{n:02}\nmore {n}" for n in range(2, 40, 2))
    assert len(browser.find_transcript(quiet)) == 60       # a pause in the middle is not the end


def test_an_ai_that_keeps_on_looking_is_stopped(folder, pretend, monkeypatch):
    pretend.length, pretend.video, allowed = 200, video_answer, options(pretend)
    monkeypatch.setattr(mcp_server, "FIRST_PASS", 1e-6)                  # answer when all is done: each run is a new server
    (_, made), = run(folder, ("record_tab", {"whole_video": True}), **allowed)
    name = made[0].split("Recording name: ")[1].split("\n")[0]
    look, zoom = ("look_closer", {"recording": name, "see": [20]}), ("zoom", {"source": name, "seconds": 20})
    looks = run(folder, *[look, zoom] * 6, look, zoom, **allowed)
    assert [failed for failed, _ in looks] == [False] * 12 + [True] * 2 and "LIMIT REACHED" in looks[12][1][0]
    monkeypatch.setattr(mcp_server, "NEW_QUESTION", -1)                  # the person asked something else
    assert not any(failed for failed, _ in run(folder, *[look] * 14, **allowed))


def test_a_recording_ends_before_the_drive_is_full(folder, pretend, monkeypatch):
    monkeypatch.setattr(mcp_server, "FULL_DISK", 10 ** 18)
    pretend.length, pretend.video = 200, video_answer
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert not failed and "drive is nearly full" in parts[0] and "Only 1 of 50 moments were seen" in parts[0], parts


def test_a_short_video_with_only_a_few_lines_of_speech(folder, pretend):
    """A 19 second video has three lines, too few to tell from a chapter list in the page's text."""
    rows = "0:01\n1 second\nin front of the elephants\n0:07\n7 seconds\nlong trunks\n0:16\n16 seconds\nthat is all"
    pretend.length, pretend.lines = 19, rows
    pretend.page = "Intro\n0:00\nEnd\n0:17\nTranscript\n" + rows + "\n10:40\nAnother video\n"
    pretend.video = lambda t: {"data": as_text(screen("741")), "sharp": 1920}
    (failed, made), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert not failed and "No speech" not in made[0], made
    name = made[0].split("Recording name: ")[1].split("\n")[0]
    (_, said), = run(folder, ("whole_recording", {"recording": name}), **options(pretend))
    assert all(words in "".join(p for p in said if isinstance(p, str))
               for words in ("in front of the elephants", "long trunks", "that is all"))


def test_the_first_lines_of_a_long_talk_are_not_taken_for_all_of_it(pretend):
    pretend.lines = "0:01\nwelcome\n0:07\nto this long talk"
    with browser.TabLink(browser.list_tabs(pretend.port)[0], pretend.port) as link:
        assert link.transcript() == [] == link.transcript(3600) and len(link.transcript(19)) == 2


def test_a_recording_that_becomes_ready_while_it_is_opened(folder, pretend, monkeypatch):
    """Between finding the unfinished recording and reading it, it got its final name: "Error executing tool record_tab"."""
    load, put_away = mcp_server.Session.load, mcp_server.put_away
    monkeypatch.setattr(mcp_server.Session, "load", lambda path: (time.sleep(1.5 if str(path).endswith(".unfinished") else 0), load(path))[1])
    monkeypatch.setattr(mcp_server, "put_away", lambda *given: (time.sleep(2), put_away(*given))[1])
    monkeypatch.setattr(mcp_server, "FULL_DISK", 10 ** 18)
    monkeypatch.setattr(mcp_server, "SHORT_VIDEO", 0)
    pretend.length, pretend.video = 200, video_answer
    (failed, parts), = run(folder, ("record_tab", {"whole_video": True}), **options(pretend))
    assert not failed and "Recording name" in parts[0], parts
