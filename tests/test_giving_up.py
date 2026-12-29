"""Saying so when a website answers with an error, or when nothing helps any more (found on legislation.gov.uk, 28 December 2026)."""

import pytest

pytest.importorskip("mcp")

from changeview import browser

from test_control import open_desk
from test_web import LOOK, act, press, use

PAGE = """<!doctype html><title>Web desk</title><h1>Welcome</h1><p id="out">Nothing yet</p><a href="/missing.html">Missing page</a>
<button>Dead button</button><button onclick="out.textContent = 'Now ' + Math.random()">Live button</button>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Web desk")


@pytest.fixture(autouse=True)
def at_the_start(site):
    port = site["browser_port"]
    with browser.TabLink(browser.list_tabs(port)[0], port) as link:
        link._run("location.pathname === '/missing.html' && history.back()")
        link.listen(1.0)


def text(answer) -> str:
    return "\n".join(a for a in answer if isinstance(a, str))


def test_four_answers_without_news(site):
    dead, live = act(press("Dead button")), act(press("Live button"))
    said = [text(a) for a in use(site, LOOK, dead, dead, dead, live, dead, dead, dead, dead, dead, live)]      # the first press shows a frame around the button, which is news
    assert ["nothing on the page changed" in s for s in said] == [False] * 9 + [True, False]


def test_an_error_page_is_named_once(site):
    first, gone, again = (text(a) for a in use(site, LOOK, act(press("Missing page")), act({"do": "look"})))
    assert "answered with error" not in first
    assert "answered with error 404" in gone
    assert "answered with error" not in again
