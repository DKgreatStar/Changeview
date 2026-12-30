"""The automatic round: tries every list, tick box and search of a page, says what each did, and puts it all back."""

import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import browser
from changeview.web import build_web_server
from test_control import open_desk

PAGE = """<!doctype html><title>Boat hire</title><h1>Boats</h1>
<label>Kind <select id=kind><option>All kinds</option><option>Canoe</option><option>Sail</option></select></label>
<label>Sort by <select id=sort><option>Name (A to Z)</option><option>Price (high to low)</option></select></label>
<label><input type=checkbox id=free> Free today</label>
<label>Search boats <input type=search id=q></label><button id=clear type=button>Clear filters</button>
<div id=list></div>
<form id=book><label>Your name <input id=who></label><label>Boat <select id=boat><option>Otter</option><option>Heron</option></select></label><button>Book now</button></form><p id=booked></p>
<script>
const boats = [['Heron Blue','Canoe',12,1],['Otter Creek','Canoe',9,0],['Morning Tern','Sail',40,1],['Silver Gull','Sail',35,1],['Willow Drift','Canoe',15,0]], $ = id => document.getElementById(id);
const show = () => { let l = boats.filter(b => (!$('kind').selectedIndex || b[1] === $('kind').value) && (!$('free').checked || b[3]) && b[0].toLowerCase().includes($('q').value));
  l.sort((a, b) => $('sort').selectedIndex ? a[2] - b[2] : a[0] < b[0] ? -1 : 1);
  $('list').innerHTML = l.map(b => `<article class=card><h3>${b[0]}</h3><p>${b[1]}</p><p>$${b[2]}</p></article>`).join('') || 'No boats'; };
['kind', 'sort', 'free', 'q'].forEach(i => $(i).addEventListener('input', show)); $('clear').onclick = () => { $('kind').selectedIndex = 0; $('q').value = ''; show(); };
$('book').onsubmit = e => { e.preventDefault(); $('booked').textContent = 'Booked'; }; show();
</script>"""


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Boat hire")


def test_everything_harmless_is_tried_and_put_back(desk):
    async def go():
        async with Client(build_web_server(desk["browser_port"], checking=True)) as client:
            await client.call_tool("look_at_tab", {})
            return (await client.call_tool("try_controls", {})).content[0].text
    told = asyncio.run(go())
    kind = told.split('List "Sort')[0]
    assert '"Canoe"' in kind and "Heron Blue | Canoe" in kind and "Silver Gull" in kind.split('"Sail"')[1]
    assert "Otter Creek" in told.split('  "Price (high to low)": ')[1].split("\n")[0]        # the cheapest first: the AI can see that this is wrong
    capital = told.split("'Heron': ")[1].split("\n")[0]
    assert "Heron Blue" in told.split("'heron': ")[1].split("\n")[0] and "Heron Blue" not in capital
    assert '"Free today" is still "on"' in told
    assert "Your name" not in told and "Book" not in told
    with browser.TabLink(browser.find_tab("Boat hire", desk["browser_port"]), desk["browser_port"]) as link:
        assert link._run("[$('kind').selectedIndex, $('sort').selectedIndex, $('free').checked, $('q').value, $('booked').textContent].join()") == "0,0,false,,"
