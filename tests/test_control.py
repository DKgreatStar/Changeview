"""Acting in a tab and measuring a page: small pieces first, then a real browser when there is one."""

import contextlib
import functools
import http.server
import socket
import subprocess
import threading
import time

import numpy as np
import pytest

pytest.importorskip("mcp")

from changeview import browser
from changeview.browser import BrowserProblem
from changeview.cli import mcp_config
from changeview.control import Hands, find_flashes, nearly_same, read_news
from changeview.motion import movements, moving_things

from test_mcp import folder, run, tool_names  # noqa: F401  (folder is a fixture)

PAGE = """<!doctype html><title>Test desk</title><style>body{margin:0;font:20px Arial;background:#fff}
button,input{position:absolute;font:20px Arial;height:40px;width:180px}#ball{position:absolute;left:900px;top:300px;width:60px;height:60px;background:#d0342c;display:none}#out{position:absolute;left:40px;top:500px}
</style><p style="position:absolute;left:40px;top:420px;color:#ddd">Barely visible words</p>
<button style="left:40px;top:40px" onclick="say('Saved')">Save</button>
<button style="left:240px;top:40px" onclick="say('Gone soon');setTimeout(()=>say(''),500)">Flash</button>
<button style="left:440px;top:40px" onclick="throw new Error('order 7 failed')">Break</button>
<button style="left:640px;top:40px" onclick="say(confirm('Delete it?') ? 'Deleted' : 'Kept')">Delete</button>
<button style="left:840px;top:40px">Dead</button>
<input style="left:40px;top:140px" oninput="say('Typed ' + this.value)">
<input type=password style="left:240px;top:140px" value="hunter2">
<div id=out></div><div id=ball></div><img src="missing.png" style="position:absolute;left:40px;top:200px" width=50 height=50>
<select id=size style="position:absolute;left:440px;top:140px;height:40px;width:180px"><option>Small<option>Large</select>
<input type=date id=day style="left:640px;top:140px">
<script>onkeydown=e=>{if(e.key==='g'){ball.style.display='block';const b=performance.now();
setInterval(()=>ball.style.left=900-(performance.now()-b)/20+'px',20)}};function say(t){out.innerHTML = t && `<b style="font-size:60px">${t}</b>`}</script>"""


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Test desk")


def open_desk(tmp_path_factory, page, title):
    """A real browser with one page in it. Also used by test_web.py."""
    if not browser.find_browser():
        pytest.skip("no Chrome, Edge or Chromium here")
    home = tmp_path_factory.mktemp("desk")
    (home / "site").mkdir()
    (home / "site" / "index.html").write_text(page, encoding="utf-8")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                          functools.partial(Quiet, directory=str(home / "site")))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    with socket.create_server(("127.0.0.1", 0)) as unused:
        port = unused.getsockname()[1]
    program = browser.open_browser(f"http://127.0.0.1:{web.server_port}/", port, home / "profile",
                                   ("--headless=new", "--window-size=1280,800"))
    try:
        for _ in range(300):                   # a busy computer can take long to start a browser
            with contextlib.suppress(BrowserProblem):
                if any(t.title == title for t in browser.list_tabs(port)):
                    break
            time.sleep(0.1)
        yield {"allow_browser": True, "allow_control": True, "browser_port": port}
    finally:
        try:
            with browser.TabLink(browser.list_tabs(port)[0], port) as link:
                link.call("Browser.close", 5)
        except (BrowserProblem, IndexError):
            pass
        try:
            program.wait(20)
        except subprocess.TimeoutExpired:
            program.kill()
            program.wait(20)
        web.shutdown()


SMALL = 960 / 1280                             # the picture is this much smaller than the page


def click(x, y=60, **more):
    return ("act_in_tab", {"steps": [{"do": "click", "x": x * SMALL, "y": y * SMALL}], **more})


def words(parts):
    return "\n".join(p for p in parts if isinstance(p, str))


# ---- permission ----------------------------------------------------------
def test_acting_needs_its_own_permission(folder):
    assert "act_in_tab" not in tool_names(folder)
    assert "act_in_tab" not in tool_names(folder, allow_browser=True)
    assert "act_in_tab" in tool_names(folder, allow_browser=True, allow_control=True)


def test_connection_settings_for_acting():
    assert '"--allow-browser",\n        "--allow-control"' in mcp_config(["."], False, allow_control=True)
    assert "--allow-control" not in mcp_config(["."], False, allow_browser=True)


# ---- the pieces ----------------------------------------------------------
def plain(*boxes):
    image = np.full((400, 600, 3), 255, np.uint8)
    for x, y, w, h in boxes:
        image[y:y + h, x:x + w] = 30
    return image


def test_moving_things_are_measured():
    def ball(x, y, size=30):
        image = np.full((400, 600, 3), 255, np.uint8)
        image[50:80, 50:90] = (200, 0, 0)              # stands still
        image[y - size:y + size, x - size:x + size] = (40, 50, 210)
        return image
    move, = movements(10.0, ball(200, 150), 10.5, ball(210, 170))
    assert (round(move.x), round(move.y), move.width, move.color) == (210, 170, 60, "#d23228")
    assert abs(move.right - 20) < 1 and abs(move.down - 40) < 1
    assert movements(10.0, ball(200, 150), 10.5, ball(200, 150)) == []
    # A large thing that moves a little changes only at its edges
    slow, = movements(10.0, ball(300, 200, 60), 10.5, ball(306, 200, 60))
    assert (round(slow.x), slow.width) == (306, 120) and abs(slow.right - 12) < 1 and abs(slow.down) < 1


def scene(t, slide=0.0):
    """A patterned wall that slides past, a vase that moves by itself, and a falling ball."""
    noise = np.random.default_rng(5)
    wall = np.kron(noise.integers(90, 200, (30, 150, 3), np.uint8), np.ones((20, 20, 1), np.uint8))
    start = 1000 - round(slide * t)
    image = wall[:540, start:start + 960].copy()
    for x, y, size, color in ((300 + 100 * t, 400, 60, (60, 40, 180)), (650, 100 + 500 * t * t, 34, (30, 200, 240))):
        x, y = round(x), round(y)
        image[y - size:y + size, x - size:x + size] = color
        image[y - size // 2:y, x - size // 2:x] = (20, 20, 20)
    return image


def test_a_falling_thing_gets_a_formula():
    camera, things = moving_things([(k / 12, scene(0.3 + k / 12)) for k in range(6)])
    assert camera is None
    ball = min(things, key=lambda m: abs(m.x - 650))
    vase = min(things, key=lambda m: abs(m.y - 400))
    assert 800 < ball.down_change < 1200 and abs(ball.right_change) < 100
    assert abs(vase.right - 100) < 12 and vase.right_change == vase.down_change == 0


def test_a_plain_thing_is_followed_by_its_outline():
    """One flat color: its inside looks the same everywhere, and two pictures alone are a pixel off."""
    def look(t, off=0):
        image = np.full((540, 960, 3), 255, np.uint8)
        x = round(700 - 38 * t) + off
        image[230:276, x:x + 46] = (44, 52, 208)
        return image
    _, (ball,) = moving_things([(k * 0.08, look(k * 0.08, off=-(k == 5))) for k in range(6)])
    assert abs(ball.right + 38) < 6 and abs(ball.down) < 2


def test_a_sliding_camera_is_told_apart_from_things():
    camera, things = moving_things([(k / 12, scene(k / 12, 120)) for k in range(6)])
    assert camera and abs(camera.right - 120) < 12 and abs(camera.down) < 6
    assert len(moving_things([(k / 12, scene(0)) for k in range(6)])[1]) == 0


def test_only_things_that_came_and_went_are_flashes():
    toast, stays = (300, 300, 200, 50), (20, 20, 100, 40)
    (t, area), = find_flashes([(0, plain()), (0.2, plain(toast, stays)), (1, plain(stays)), (2, plain(stays))])
    assert t == 0.2 and area.shape[:2] == (66, 216)
    assert not find_flashes([(0, plain()), (0.2, plain(stays)), (1, plain(stays))])
    assert not find_flashes([(0, plain()), (0.2, plain((50, 50, 2, 24))), (1, plain())])      # a cursor


def test_a_blinking_cursor_counts_as_calm():
    assert nearly_same(plain(), plain((50, 50, 2, 24)))
    assert not nearly_same(plain(), plain((50, 50, 60, 24)))
    assert not nearly_same(plain(), plain()[:300])


def test_only_new_errors_are_read():
    class Link:
        news = [{"method": "Log.entryAdded", "params": {"entry": {
                    "level": "error", "source": "network", "text": "404", "timestamp": t,
                    "url": f"https://shop.test/{t}?key=secret"}}} for t in (5, 15)]
    assert read_news(Link, 10) == (["network error: 404 https://shop.test/15"], 15)


def test_unknown_keys_are_refused():
    class Link:
        sent = []

        def _run(self, script):
            return 1280

        def call(self, method, **given):
            self.sent.append((method, given))
    hands = Hands(Link(), 1280, 1)
    for wrong in ("ctrl+nothing", "hyper+a", ""):
        with pytest.raises(BrowserProblem, match="Unknown key"):
            hands._key(wrong)
    hands._key("ctrl+a")
    assert Link.sent[-2][1]["modifiers"] == 2 and "text" not in Link.sent[-2][1]


# ---- a real browser ------------------------------------------------------
def test_positions_must_be_known_first(folder, desk):
    (failed, parts), = run(folder, click(100), **desk)
    assert failed and "look_at_tab first" in parts[0]


def test_acting_shows_only_what_changed(folder, desk):
    whole, saved, _, dead, typed = run(
        folder, ("look_at_tab", {}), click(100), click(900), click(900),
        ("act_in_tab", {"steps": [{"do": "click", "x": 100 * SMALL, "y": 160 * SMALL},
                                  {"do": "type", "text": "abc"}, {"do": "key", "text": "backspace"}]}), **desk)
    assert not saved[0] and 'click on button "Save"' in saved[1][0]
    areas = [p for p in saved[1] if not isinstance(p, str)]
    assert areas and sum(p.size for p in areas) < whole[1][1].size / 4, words(saved[1])
    assert 'button "Dead"' in dead[1][0] and "Nothing has visibly changed" in words(dead[1])
    assert "typed 3 characters; pressed backspace" in typed[1][0]


def test_an_unchanged_hidden_tab_can_be_looked_at_again(folder, desk):
    """Browsers draw nothing new for such a tab, and pictures of it used to wait forever."""
    port = desk["browser_port"]
    tab, = browser.list_tabs(port)
    with browser.TabLink(tab, port) as link:
        link.call("Target.createTarget", url="about:blank")        # now the test page is behind it
        link.wake()
        began = time.monotonic()
        for _ in range(4):
            link.picture()
        assert time.monotonic() - began < 8
        for other in browser.list_tabs(port):
            if other.id != tab.id:
                link.call("Target.closeTarget", targetId=other.id)


TRIES = 3          # the message shows for half a second, and a busy computer can draw nothing in that time


def test_brief_messages_are_caught_between_steps(folder, desk):
    steps = [{"do": "click", "x": 300 * SMALL, "y": 60 * SMALL}, {"do": "wait", "amount": 1.5},
             {"do": "click", "x": 900 * SMALL, "y": 60 * SMALL}]
    for _ in range(TRIES):
        _, (failed, parts) = run(folder, ("look_at_tab", {}), ("act_in_tab", {"steps": steps}), **desk)
        if "only briefly" in words(parts):
            break
    assert not failed and "only briefly" in words(parts)


def test_brief_messages_are_caught_when_the_first_picture_is_late(folder, desk, monkeypatch):
    """On a slow computer the click came first, and without a picture from before it nothing could be compared."""
    start, listen, take = browser.TabLink.call, browser.TabLink.listen, browser.TabLink._next
    began, held = [0.0], []

    def hold(link):
        """Pictures of the first 0.7 seconds only arrive after that."""
        if link.stream is None:
            return
        if time.monotonic() - began[0] < 0.7:
            held.extend(link.stream)
            link.stream.clear()
        elif held:
            link.stream[:0] = [(time.monotonic(), data) for _, data in held]
            held.clear()

    def call(link, method, *args, **given):
        if method == "Page.startScreencast" and given.get("quality") == 80:
            began[0] = time.monotonic()
        return start(link, method, *args, **given)

    def late(what):
        def then(link, *args):
            answer = what(link, *args)
            hold(link)
            return answer
        return then
    monkeypatch.setattr(browser.TabLink, "call", call)
    monkeypatch.setattr(browser.TabLink, "listen", late(listen))
    monkeypatch.setattr(browser.TabLink, "_next", late(take))
    _, (failed, parts) = run(folder, ("look_at_tab", {}), click(300), **desk)
    assert not failed and "only briefly" in words(parts)


def test_brief_messages_and_errors_are_caught(folder, desk):
    for _ in range(TRIES):
        _, flash, broken, again = run(folder, ("look_at_tab", {}), click(300), click(500), click(900), **desk)
        if "only briefly" in words(flash[1]):
            break
    assert "only briefly" in words(flash[1]) and any(not isinstance(p, str) for p in flash[1])
    assert "order 7 failed" in words(broken[1])
    assert "order 7 failed" not in words(again[1])         # each error is reported once


def test_pop_up_boxes_do_not_freeze_anything(folder, desk):
    _, kept, deleted = run(folder, ("look_at_tab", {}), click(700), click(700, answer_boxes="ok"), **desk)
    assert not kept[0], words(kept[1])
    assert "Delete it?" in words(kept[1]) and "with Cancel" in words(kept[1])
    assert not deleted[0], words(deleted[1])
    assert "with OK" in words(deleted[1])


def test_passwords_are_never_read_out(folder, desk):
    _, clicked, checked = run(folder, ("look_at_tab", {}), click(300, 160), ("check_tab", {}), **desk)
    assert "password field" in clicked[1][0] and "hunter2" not in words(clicked[1] + checked[1])


def test_lists_and_date_fields_take_a_value(folder, desk):
    """Clicks and typing used to be lost there without a word."""
    _, listed, chosen, dated, wrong = run(
        folder, ("look_at_tab", {}), click(530, 160), ("act_in_tab", {"steps": [{"do": "type", "text": "Large"}]}),
        ("act_in_tab", {"steps": [{"do": "click", "x": 700 * SMALL, "y": 160 * SMALL}, {"do": "type", "text": "2027-03-05"}]}),
        ("act_in_tab", {"steps": [{"do": "type", "text": "next Friday"}]}), **desk)
    assert "Small, Large" in listed[1][0] and "set to Large" in chosen[1][0] and "set to 2027-03-05" in dated[1][0]
    assert wrong[0] and "Write it like 2026-12-31" in wrong[1][0]
    with browser.TabLink(browser.list_tabs(desk["browser_port"])[0], desk["browser_port"]) as link:
        assert link._run("size.value + day.value") == "Large2027-03-05"


def test_a_page_is_measured(folder, desk):
    (failed, parts), = run(folder, ("check_tab", {}), **desk)
    assert not failed
    for expected in ('low contrast: p "Barely visible words"', "field without a label", "picture did not load"):
        assert expected in parts[0], parts[0]
    assert '"Save"' not in parts[0]                        # nothing is wrong with it


def test_something_that_never_stands_still(folder, desk):
    """Last, because the ball keeps rolling."""
    began = time.monotonic()
    _, moved, *_ = run(folder, ("look_at_tab", {}),
                       ("act_in_tab", {"steps": [{"do": "key", "text": "g"}, {"do": "wait", "amount": 0.3}],
                                       "moving": True}), **desk)
    said = words(moved[1])
    assert "Moving now" in said and "whole view" not in said      # one ball on a blank page is not a camera
    color = said.split("per second): #")[1][:6]             # the stream's pictures are slightly compressed
    assert all(abs(int(color[k:k + 2], 16) - want) <= 4 for k, want in ((0, 0xd0), (2, 0x34), (4, 0x2c)))
    speed = float(said.split("speed x=")[1].split(" ")[0])
    assert -56 < speed < -25                                # 50 page pixels a second, in a smaller picture
    assert time.monotonic() - began < 15
