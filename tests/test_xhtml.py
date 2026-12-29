"""Pages sent as XHTML name their elements in small letters (found on legislation.gov.uk, 28 December 2026)."""

import pytest

pytest.importorskip("mcp")

from changeview import browser

from test_control import open_desk
from test_web import LOOK, act, fill, press, use

PAGE = """<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>Web desk</title></head><body><h1>Acts</h1><p id="out">Nothing done yet</p>
<label for="title">Title: <em>(or keywords)</em></label><input type="text" id="t" name="title" /><label for="y">Year:</label><input type="text" id="y" name="year" />
<label for="k">Type:</label><select id="k"><option>All</option><option>Public acts</option></select><label><input type="checkbox" id="c" /> Only in force</label>
<a href="#x" onclick="say('Went ' + [g('t').value, g('y').value, g('k').value, g('c').checked].join('/'))">Go there</a><table><tr><td>Hearing Aid Council Act 1968</td><td>1968 c. 50</td></tr></table>
<script>function g(i){return document.getElementById(i)}function say(s){document.getElementById('out').textContent=s}</script></body></html>""".replace('for="title"', 'for="t"')


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    for given in open_desk(tmp_path_factory, "<!doctype html><title>Web desk</title>", "Web desk"):
        home = max(tmp_path_factory.getbasetemp().glob("desk*"), key=lambda p: p.stat().st_mtime)
        (home / "site" / "acts.xhtml").write_text(PAGE, encoding="utf-8")
        port = given["browser_port"]
        with browser.TabLink(browser.find_tab("Web desk", port), port) as link:
            link._run("location.href = '/acts.xhtml'")
            link.listen(1.5)
            assert link._run("document.contentType") == "application/xhtml+xml"
        yield given


def test_fields_links_and_tables_are_recognised(site):
    first = use(site, LOOK)[0][1]
    for part in ('heading "Acts"', 'field "Title: (or keywords)"', 'field "Year:"', 'menu "Type:"', 'checkbox "Only in force"', 'link "Go there"', 'row "Hearing Aid Council Act 1968 | 1968 c. 50"'):
        assert part in first


def test_filling_in(site):
    _, a = use(site, LOOK, act(fill("Title:", "hearing"), fill("Year:", "1968"), fill("Type:", "Public acts"), fill("Only in force", "on"), press("Go there")))
    assert "Went hearing/1968/Public acts/true" in a[1]
