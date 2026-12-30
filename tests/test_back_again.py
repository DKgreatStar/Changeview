"""A dialog hides the page behind it. When it closes, only what is different is sent, and nothing that changed goes unsaid."""

import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview.web import build_web_server
from test_control import open_desk

LONG = "All costs of the season are shared equally between the members, whatever the filters show. Leftover pennies go one each to the first members in the list. " \
       "Balance is paid minus share: a plus means the club owes the member money back, a minus means the member still owes the club money."
PAGE = """<!doctype html><title>Ledger</title><h1>Ledger</h1><p id=total>Total: 60 pounds</p><table id=t></table><p>LONG</p><button onclick="d.showModal()">Add entry</button>
<dialog id=d><h2>New entry</h2><label>What <input id=what></label><label>Payer <select><option>Ann</option><option>Bo</option></select></label><p>Amounts are in pounds.</p>
<p>Entries need a name.</p><p>Up to 60 letters.</p><button onclick="rows.push(what.value);show();d.close()">Save</button><button onclick="d.close()">Cancel</button></dialog>
<script>const rows = ['Rent','Paint','Rope','Cake','Fuel','Stamps','Lamps','Chairs','Prizes','Towels','Buckets','Maps'];
const show = () => { t.innerHTML = rows.map((r, i) => `<tr><td>${r}</td><td>Member ${i % 4}</td><td>${5 + i}</td></tr>`).join(''); total.textContent = `Total: ${rows.length * 5} pounds`; }; show()</script>""".replace("LONG", LONG)


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Ledger")


def test_coming_back_from_a_dialog(desk):
    async def go():
        async with Client(build_web_server(desk["browser_port"])) as client:
            say = lambda r: "\n".join(getattr(p, "text", "") for p in r.content)
            act = lambda *steps: client.call_tool("act_in_tab", {"steps": list(steps)})
            first = say(await client.call_tool("look_at_tab", {}))
            opened = say(await act({"do": "click", "name": "Add entry"}))
            cancelled = say(await act({"do": "click", "name": "Cancel"}))
            await act({"do": "click", "name": "Add entry"})
            saved = say(await act({"do": "set", "name": "What", "text": "Ladder"}, {"do": "click", "name": "Save"}))
            return first, opened, cancelled, saved
    first, opened, cancelled, saved = asyncio.run(go())
    assert LONG in first                                     # not cut off without a word
    assert "New entry" in opened and "Buckets" not in cancelled and "page from before again, as it was" in cancelled, cancelled
    assert "page from before again" in saved and "Ladder" in saved and "Total: 65 pounds" in saved and "Buckets" not in saved, saved
    assert 'Gone from it: "Total: 60 pounds"' in saved, saved
