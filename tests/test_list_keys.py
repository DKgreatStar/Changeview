"""Enter after choosing from a native list must never change what was chosen."""

import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import browser
from changeview.web import build_web_server
from test_control import open_desk

PAGE = """<!doctype html><title>Visits</title><h1>Book a visit</h1><form id=f onsubmit="sent.textContent = 'Sent ' + ++n; return false">
<label>Doctor <select id=who><option value="">Choose</option><option>Maya</option><option>Tom</option><option>Priya</option></select></label>
<label>Date <input type=date id=day></label><button type=button id=other onclick="more.textContent += 'x'">More</button><button>Book</button></form>
<p id=sent></p><p id=more></p><script>let n = 0</script>"""


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Visits")


def acted(desk, *steps):
    async def go():
        async with Client(build_web_server(desk["browser_port"])) as client:
            await client.call_tool("look_at_tab", {})
            return (await client.call_tool("act_in_tab", {"steps": list(steps)})).content[0].text
    told = asyncio.run(go())
    with browser.TabLink(browser.find_tab("Visits", desk["browser_port"]), desk["browser_port"]) as link:
        return told, link._run("[who.value, day.value, sent.textContent, more.textContent].join('|')")


def test_enter_keeps_the_choice(desk):
    enter = {"do": "key", "text": "enter"}
    told, page = acted(desk, {"do": "click", "name": "Doctor"}, enter, {"do": "set", "name": "Doctor", "text": "Priya"}, enter, enter)
    assert page == "Priya|||" and "keeps what was chosen" in told, told
    told, page = acted(desk, {"do": "click", "name": "More"}, {"do": "set", "name": "Doctor", "text": "Tom"},
                       {"do": "set", "name": "Date", "text": "2027-01-05"}, enter)
    assert page == "Tom|2027-01-05|Sent 1|x"          # enter goes to the date field and sends the form; More is not pressed again
