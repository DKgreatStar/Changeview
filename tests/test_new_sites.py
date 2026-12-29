"""What went wrong on two public websites on 28 December 2026 (NOAA, Nobel Prize), rebuilt on a local page."""

import pytest

pytest.importorskip("mcp")

from changeview import browser

from test_control import open_desk
from test_web import LOOK, act, fill, press, use

SITE = """<!doctype html><title>Web desk</title><meta charset=utf-8><style>body{margin:0;font:18px Arial;padding:20px}.gap{height:1800px}.late{height:0}</style>
<p id=out>Nothing done yet</p><label>Year <input id=year maxlength=4 value=2026></label> <label>Month <select id=month><option>Dec<option>Jul</select></label>
<table><tr><td>Ada</td><td><a href="#1" onclick="say('Ada seen')">See</a></td></tr><tr><td>Bo</td><td><a href="#2" onclick="say('Bo seen')">See</a></td></tr></table><button onclick="say('Asked for '+month.value+' '+kept)">Plot</button><p>One half of the prize was given to a man, the other half to <a href="#c" onclick="say('Wrapped one')">Wrapped<br>Person</a> <a href="#d" onclick="say('Wrong one')">Next Name</a></p><div class=gap></div>
<div id=shift class=late></div><p><a href="#a" onclick="say('Right one')">Kenso Example</a></p><p><a href="#b" onclick="say('Wrong one')">Other Person</a></p><div class=gap></div>
<script>history.scrollRestoration='manual';function say(t){out.textContent=t}let kept='2026',pushed=false;
year.onkeyup=()=>{if(year.value.length===4&&year.value!==year.defaultValue)kept=year.defaultValue=year.value};month.onchange=()=>{year.value=kept};
onscroll=()=>{if(scrollY>900&&!pushed){pushed=true;let h=0;const grow=()=>{h+=60;shift.style.height=h+'px';if(h<240)setTimeout(grow,40)};setTimeout(grow,30)}};
document.documentElement.style.overflowAnchor='none'</script>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


@pytest.mark.parametrize("way", [[fill("Year", "2027")], [press("Year"), {"do": "key", "text": "ctrl+a"}, {"do": "type", "text": "2027"}]])
def test_a_field_that_only_listens_for_keys(site, way):
    _, a = use(site, LOOK, act(*way, fill("Month", "Jul"), press("Plot")))
    assert not a[0] and "Asked for Jul 2027" in a[1]


@pytest.mark.parametrize("text", ["O'Neil & co.", "naïve café é", "ends with 9", "日本", "x"])
def test_typed_text_arrives_whole(site, text):
    port = site["browser_port"]
    use(site, LOOK, act({"do": "click", "name": "Year"}))
    with browser.TabLink(browser.find_tab("Web desk", port), port) as link:
        from changeview.control import Hands
        link._run("year.maxLength = 99; year.value = ''; year.focus()")
        Hands(link, 960, 1.0)._write(text)
        assert link._run("year.value") == text


@pytest.mark.parametrize("step", [press("[See]", near="Bo | [See]"), press("See", near="Bo")])
def test_the_marks_of_a_row_can_be_copied(site, step):
    first, a = use(site, LOOK, act(step))
    assert "Bo | [See" in first[1]
    assert "Bo seen" in a[1]


def test_a_link_over_two_lines(site):
    _, a = use(site, LOOK, act(press("Wrapped Person")))
    assert not a[0] and "Wrapped one" in a[1]


def test_a_page_that_grows_while_it_is_scrolled(site):
    _, a = use(site, LOOK, act(press("Kenso Example")))
    assert not a[0] and "Right one" in a[1]
