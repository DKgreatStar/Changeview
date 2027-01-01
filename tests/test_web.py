"""The web mode, in a real browser when there is one. Every value is checked in the page itself, not only in the answer."""

import asyncio
import base64
import time

import cv2
import numpy as np
import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import browser, web
from changeview.cli import main, mcp_config
from changeview.page import ask_again
from changeview.web import build_web_server, only_the_cursor

from test_control import SMALL, open_desk
from test_mcp import folder  # noqa: F401

SITE = """<!doctype html><title>Web desk</title><style>body{margin:20px;font:18px Arial;background:#fff}.gap{height:1500px}
button,input,select{font:18px Arial;margin:4px}.map{width:700px;height:400px;overflow:hidden;position:relative;cursor:grab}canvas{position:absolute}</style>
<h1>Bookings</h1><p id=out>Nothing done yet</p>
<label>Day <input type=date id=day max="2027-12-31"></label><label>Hour <input type=time id=hour></label>
<label>Size <select id=size><option>Small<option>Medium<option>Extra large<option disabled>Gone</select></label>
<label>Guest <input id=guest></label><label><input type=checkbox id=pets> Pets</label>
<label>Volume <input type=range id=volume min=0 max=10 step=2 value=4></label><input type=password id=secret aria-label="Secret" value="hunter2">
<button class=icon id=star onclick="say('Star pressed')"><svg width=24 height=24><circle cx=12 cy=12 r=9 fill="#d33"/></svg></button>
<table><tr><td>Order 11</td><td><button onclick="say('Opened 11')">Open</button></td></tr>
<tr><td>Order 12</td><td><button onclick="say('Opened 12')">Open</button></td></tr></table>
<button onclick="toast.textContent='Saved for now';setTimeout(()=>toast.textContent='',600)">Flash</button><b id=toast style="font-size:50px"></b>
<div class=gap></div>
<button class=icon id=bin onclick="say('Bin pressed')"><svg width=24 height=24><rect x=4 y=4 width=16 height=16 fill="#236"/></svg></button>
<button class=icon id=cart onclick="say('Cart pressed')"><svg width=24 height=24><title>Shopping cart</title><rect width=20 height=9 y=8 fill="#283"/></svg></button>
<button onclick="say('Sent')">Send request</button>
<div class=map id=map><canvas id=c width=1800 height=1000></canvas></div>
<script>function say(t){out.textContent=t}
const g=c.getContext('2d');g.fillStyle='#e8efe4';g.fillRect(0,0,1800,1000);let r=7;const n=()=>(r=r*16807%2147483647)/2147483647;
for(let i=0;i<500;i++){g.fillStyle=`hsl(${n()*360} 40% 60%)`;g.fillRect(n()*1800,n()*1000,10+n()*40,8+n()*30)}
g.fillStyle='#c00';g.beginPath();g.arc(1600,850,22,0,7);g.fill();let px=0,py=0,held=null,went=0;
const put=()=>{px=Math.min(0,Math.max(-1100,px));py=Math.min(0,Math.max(-600,py));c.style.left=px+'px';c.style.top=py+'px'};
map.onmousedown=e=>{held=[e.clientX-px,e.clientY-py];went=0;e.preventDefault()};onmousemove=e=>{if(held){went++;px=e.clientX-held[0];py=e.clientY-held[1];put()}};
onmouseup=()=>held=null;map.onclick=e=>{const b=c.getBoundingClientRect();if(went<2&&Math.hypot(e.clientX-b.left-1600,e.clientY-b.top-850)<22)say('Depot found')};</script>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


def the_tab(port, seconds=15):
    """The test page. While the browser changes to another website it can have no page for a moment."""
    until = time.monotonic() + seconds
    while True:
        try:
            return browser.find_tab("Web desk", port)
        except browser.BrowserProblem:
            if time.monotonic() > until:
                raise
            time.sleep(0.1)


def reload(link, seconds=30):
    """Load the page afresh and wait until all of it is there. A busy computer can take long for that."""
    link._run("window.before_reload = true")
    link.call("Page.reload")
    until = time.monotonic() + seconds
    while not ask_again(link, "!window.before_reload && document.readyState === 'complete'"):
        assert time.monotonic() < until, "the page did not finish loading"
        link.listen(0.05)
    link.listen(0.8)                           # for what the page's own scripts do once it is there


def use(site, *calls):
    """A fresh page and server. Returns [(is_error, text, [pictures]), ...]"""
    port = site["browser_port"]
    with browser.TabLink(the_tab(port), port) as link:
        reload(link)

    async def go():
        results = []
        async with Client(build_web_server(port)) as client:
            for call in calls:
                if callable(call):             # something that happens in between
                    call()
                    continue
                name, given = call
                reply = await client.call_tool(name, given)
                pictures = [cv2.imdecode(np.frombuffer(base64.b64decode(p.data), np.uint8), cv2.IMREAD_COLOR) for p in reply.content if p.type != "text"]
                results.append((bool(reply.is_error), "\n".join(p.text for p in reply.content if p.type == "text"), pictures))
        return results
    return asyncio.run(go())


def page(site, script):
    port = site["browser_port"]
    with browser.TabLink(the_tab(port), port) as link:
        return link._run(script)


LOOK = ("look_at_tab", {})


def act(*steps, **more):
    return ("act_in_tab", {"steps": list(steps), **more})


def fill(name, text, **more):
    return {"do": "set", "name": name, "text": text, **more}


def press(name, **more):
    return {"do": "click", "name": name, **more}


# ---- starting it ---------------------------------------------------------
def test_it_offers_only_its_own_tools():
    async def go():
        async with Client(build_web_server()) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert asyncio.run(go()) == {"list_tabs", "look_at_tab", "act_in_tab", "open_picture"}


def test_it_connects_next_to_the_ordinary_server(capsys):
    settings = mcp_config(None, False, web=True)
    assert '"changeview-web"' in settings and '"--web"' in settings and "--allow" not in settings
    assert '"--browser-port"' in mcp_config(None, False, web=True, browser_port=9333)
    assert main(["mcp-config", "--web", "--allow-screen"]) != 0


def test_the_ordinary_server_is_not_touched_by_it(folder):  # noqa: F811
    from changeview.mcp_server import build_server

    async def go():
        async with Client(build_server([str(folder)], allow_browser=True, allow_control=True)) as client:
            return {t.name: t for t in (await client.list_tools()).tools}
    tools = asyncio.run(go())
    assert "open_picture" not in tools and "on_map" not in str(tools["act_in_tab"])


# ---- using a page --------------------------------------------------------
def test_the_whole_page_is_text(site):
    (failed, said, pictures), = use(site, LOOK)
    assert not failed
    for expected in ('heading "Bookings"', 'field "Day"', '"Size" = Small', 'button "Send request"', "Order 12"):
        assert expected in said, said
    assert "hunter2" not in said
    assert sum(p.size for p in pictures) < 960 * 600


def test_every_kind_of_field_is_filled_in(site):
    _, (failed, said, _) = use(site, LOOK, act(fill("Day", "2027-03-05"), fill("Hour", "14:30"), fill("Size", "extra large"),
                                               fill("Guest", "Ada"), fill("Pets", "on"), fill("Volume", "6")))
    assert not failed and "STOPPED" not in said, said
    assert page(site, "[day.value, hour.value, size.value, guest.value, pets.checked, volume.value].join('|')") == \
        "2027-03-05|14:30|Extra large|Ada|true|6"


@pytest.mark.parametrize("name, value, told", [("Day", "5 March 2027", "2026-12-31"), ("Size", "Huge", "Medium"), ("Size", "Gone", "Medium"),
                                              ("Volume", "7", "nearest"), ("Colour", "red", "nothing on the page")])
def test_a_value_that_does_not_fit_stops_everything_after_it(site, name, value, told):
    _, (_, said, _) = use(site, LOOK, act(fill(name, value), press("Send request")))
    assert "STOPPED" in said and told in said and "the 1 steps after it were not" in said, said
    assert page(site, "out.textContent + size.value + day.value + volume.value") == "Nothing done yetSmall4"


def test_clicking_a_list_or_typing_a_date_is_never_silently_lost(site):
    x, y = page(site, "(r => [r.left + r.width / 2, r.top + r.height / 2])(size.getBoundingClientRect())")
    _, listed, typed = use(site, LOOK, act({"do": "click", "x": x * SMALL, "y": y * SMALL}),
                           act(press("Day"), {"do": "type", "text": "2027-03-05"}))
    assert "Small, Medium, Extra large" in listed[1], listed[1]
    assert page(site, "day.value") == "2027-03-05", typed[1]


def test_text_without_a_cursor_is_refused(site):
    _, (_, said, _) = use(site, LOOK, act({"do": "type", "text": "lost"}))
    assert "STOPPED" in said and "would be lost" in said


def test_the_same_name_twice_needs_what_is_next_to_it(site):
    _, unclear, clear = use(site, LOOK, act(press("Open")), act(press("Open", near="Order 12")))
    assert "2 things are called" in unclear[1] and "Order 11" in unclear[1]
    assert "Opened 12" in clear[1]


def test_an_icon_without_a_name_further_down_is_not_given_a_wrong_place(site):
    (_, said, _), = use(site, LOOK)
    lower = [n for n in said.splitlines() if "unnamed" in n and "not in view" in n]
    upper = [n for n in said.splitlines() if "unnamed" in n and " at " in n and n.startswith("button")]
    assert len(lower) == 1 and len(upper) == 1 and "Shopping cart" in said, said
    name = lower[0].split('"')[1]
    _, (_, clicked, _), (_, other, _) = use(site, LOOK, act(press("unnamed 2")), act(press("Shopping cart")))
    assert name == "unnamed 2" and "Bin pressed" in clicked and "Cart pressed" in other, clicked + other


def test_a_number_never_stands_for_another_icon(site):
    _, (_, said, _) = use(site, LOOK, act(press("unnamed 9")))
    assert "STOPPED" in said and page(site, "out.textContent") == "Nothing done yet"


def test_only_what_changed_is_told(site):
    whole, first, nothing = use(site, LOOK, act(press("Send request")), LOOK)
    assert 'New: "Sent"' in first[1] and "Everything else on the page is as it was" in first[1]
    assert "Order 11" in whole[1] and "Order 11" not in first[1] and "Guest" not in first[1] and "Nothing on the page has changed" in nothing[1]


def test_a_blinking_cursor_is_not_news(site):
    _, _, *looks = use(site, LOOK, act(fill("Guest", "Ada")), *[act({"do": "wait", "amount": 0.1 + 0.17 * n}) for n in range(5)])
    assert all("Nothing on the page has changed" in said and not pictures for _, said, pictures in looks), looks


def test_only_a_thin_upright_line_counts_as_a_cursor():
    def drawn(w, h):
        image = np.full((200, 300, 3), 255, np.uint8)
        image[50:50 + h, 60:60 + w] = 0
        return image
    blank, box = drawn(0, 0), (40, 30, 120, 110)
    assert only_the_cursor(blank, drawn(2, 24), box) and only_the_cursor(drawn(1, 40), blank, box)
    assert not any(only_the_cursor(blank, drawn(*size), box) for size in ((9, 24), (24, 2), (2, 4), (0, 0)))


def test_looks_in_between_and_brief_messages(site):
    _, (_, said, _) = use(site, LOOK, act(press("Open", near="Order 11"), {"do": "look"}, press("Open", near="Order 12"), press("Flash")))
    assert "Look after action 1" in said and "Opened 11" in said and "Opened 12" in said and "only briefly" in said, said


def test_a_place_on_a_map_is_found_through_its_overview(site):
    """The drawing is larger than the window it slides behind, and the red spot is not in view at first."""
    async def go():
        async with Client(build_web_server(site["browser_port"])) as client:
            async def do(*steps):
                parts = (await client.call_tool("act_in_tab", {"steps": list(steps)})).content
                return ("\n".join(p.text for p in parts if p.type == "text"),
                        [cv2.imdecode(np.frombuffer(base64.b64decode(p.data), np.uint8), cv2.IMREAD_COLOR) for p in parts if p.type != "text"])
            await client.call_tool("look_at_tab", {"start_over": True})
            await do({"do": "scroll", "amount": 4000}, {"do": "wait", "amount": 0.3})
            x, y = page(site, "(r => [r.left + 350, r.top + 200])(map.getBoundingClientRect())")
            said, pictures = await do({"do": "overview", "x": x * SMALL, "y": y * SMALL})
            assert "Overview of the whole map" in said, said
            red = np.argwhere(cv2.erode(cv2.inRange(pictures[0], (0, 0, 185), (45, 45, 220)), np.ones((9, 9), np.uint8)))
            y, x = red.mean(axis=0)
            return await do({"do": "click", "x": float(x), "y": float(y), "on_map": True})
    said, _ = asyncio.run(go())
    assert "Depot found" in said and "of the overview" in said, said


def item(kind, name):
    return {"kind": kind, "name": name, "extra": "", "x": 0, "y": 0, "box": [0, 0, 1, 1]}


def test_a_sorted_list_is_told_in_its_new_order():
    books = [("Dune", "1965", "2 left"), ("Emma", "1815", "2 left"), ("Ulysses", "1922", "1 left")]
    listed = lambda order: [item("heading", "Books")] + [item(k, t) for n in order for k, t in zip(("heading", "text", "text"), books[n])] + [item("text", "Open today")]
    was, moved = web.reordered(listed([0, 1, 2]), listed([1, 2, 0]))
    assert web.in_order(moved).splitlines()[:3] == ["- Emma | 1815 | 2 left", "- Ulysses | 1922 | 1 left", "- Dune | 1965 | 2 left | Open today"]
    assert web.reordered(listed([0, 1, 2]), listed([0, 1, 2])) == ([], [])


def test_things_that_come_and_go_are_not_a_new_order():
    old = [item("text", t) for t in ("Ann", "2 left", "Ben", "1 left")]
    now = [item("text", t) for t in ("1 left", "Cid", "2 left", "Dee", "Eve")]
    assert web.reordered(old, now) == ([], [])


def test_rows_without_headings_are_told_in_their_new_order():
    old = [item("text", t) for t in ("Oslo 4", "Rome 21", "Bern 9")]
    assert web.in_order(web.reordered(old, old[::-1])[1]) == "- Bern 9\n- Rome 21\n- Oslo 4"


def test_the_order_of_a_page_is_told(site):
    move = lambda: page(site, "(() => { const s = document.createElement('div'); s.id = 'sorted'; s.innerHTML = ['Pear', 'Apple', 'Fig'].map(t => `<h3>${t}</h3><p>${t} jam</p>`).join(''); document.body.prepend(s); })()")
    turn = lambda: page(site, "(() => { const s = document.getElementById('sorted'); s.append(s.children[0], s.children[1]); })()")
    told = use(site, LOOK, move, LOOK, turn, LOOK)[-1][1]
    assert "The order changed. It is now:\n- Apple | Apple jam\n- Fig | Fig jam\n- Pear | Pear jam" in told, told


def test_a_setting_without_effect_is_said_also_between_steps(site):
    """A sort order that does nothing was once taken for one that works, because nothing said that the list had stayed as it was."""
    make = lambda: page(site, """(() => { const s = document.createElement('div'); s.innerHTML = '<label>Put in order <select id="put"><option>By name</option>'
        + '<option>Oldest first</option><option>Backwards</option></select></label><div id="rows">' + ['Apple', 'Fig', 'Pear'].map(t => `<h3>${t}</h3>`).join('') + '</div>';
        document.body.prepend(s); const r = document.getElementById('rows');
        document.getElementById('put').onchange = e => { if (e.target.value === 'Backwards') r.append(r.children[1], r.children[0]); }; })()""")
    look = {"do": "look"}
    told = use(site, LOOK, make, LOOK, act(fill("Put in order", "Oldest first"), look, fill("Put in order", "Backwards"), look))[-1][1]
    assert told.count("Look after action") == 2, told
    first, second = told.split("Look after action")[1:]
    assert "Oldest first" in first and "Nothing else changed." in first, told
    assert "The order changed. It is now:\n- Pear\n- Fig\n- Apple" in second and "Nothing else changed." not in second, told


def test_a_shortened_name_is_not_taken_for_text_cut_off_on_the_page(site):
    """A long card ended in "Rented...", and was reported as a fault of the page."""
    card = "Extension ladder with three parts, for outside walls and roofs, price 11.50 per day, weight 14 kg, rating 4.5 out of 5, Rented out"
    make = lambda: page(site, f"(() => {{ const b = document.createElement('button'); b.textContent = '{card}'; b.onclick = () => document.body.dataset.was = 'Pressed'; document.body.prepend(b); }})()")
    first = use(site, LOOK, make, LOOK)[-1][1]
    shown = next(l for l in first.splitlines() if "Extension ladder" in l)
    name = shown.split('"')[1]
    assert "(name goes on)" in shown and "..." not in shown and card.startswith(name + " "), shown
    use(site, make, LOOK, act(press(name)))
    assert page(site, "document.body.dataset.was") == "Pressed"


TEXT = """document.body.innerHTML = `<p id=story>Python was created by <a href="#g">Guido van Rossum</a> at <i><a href="#c">CWI</a></i> in the
<a href="#n">Netherlands</a> as a <b>successor</b> to <a href="#a">ABC</a>.<sup><a href="#r1">[1]</a></sup></p>
<p>Ready? <button onclick="document.title='Web desk sent'">Send</button> or <a href="#x" aria-expanded=true>Details</a></p><p>${'word '.repeat(90)}<a href="#end">The end</a></p>`"""


def test_linked_words_stay_in_their_sentence(site):
    """A page arrived as "Python was created by at in the as a successor to" (found 31 December 2026)."""
    _, looked, clicked, far = use(site, LOOK, lambda: page(site, TEXT), LOOK, act(press("CWI")), act(press("Send")))
    text = looked[1]
    assert "Python was created by [Guido van Rossum] at [CWI] in the [Netherlands] as a successor to [ABC].[1]" in text, text
    assert 'link "CWI"' not in text and 'button "Send"' in text and "Details" in text and "The end" in text
    assert not clicked[0] and page(site, "location.hash") in ("#c",) and not far[0]


LONG = """document.body.innerHTML = '<p>' + 'alpha '.repeat(30) + '<a href="#one">' + 'first link '.repeat(8) + '</a> ' + 'beta '.repeat(30) + 'LASTWORD <a href="#two">second</a> ' + 'gamma '.repeat(60) + '<a href="#three">third</a></p>'"""


def test_links_in_a_long_text_take_no_room_from_its_words(site):
    _, looked = use(site, LOOK, lambda: page(site, LONG), LOOK)
    text = looked[1]
    assert "LASTWORD [second] gamma" in text and "first link" in text and 'link "third"' in text, text


def test_links_in_one_line_need_no_quotation_marks_but_stay_apart():
    names = ["Docs", "Log in", "A | B", "Issue #13", " spaced", "About"]
    items = [{"kind": "link", "name": n, "extra": "", "x": 0, "y": 0} for n in names]
    items[5] |= {"show": True, "n": 7}
    said = web.lines(items, lambda i: web.line(i).rsplit(" at ", 1)[0])
    assert said == 'links: Docs | Log in | "A | B" | "Issue #13" | " spaced" | About #7'
    assert web.lines(items[:2], lambda i: web.line(i).rsplit(" at ", 1)[0]) == 'link "Docs"\nlink "Log in"'      # alone, as before


AROUND = """document.body.innerHTML = '<aside>' + Array.from({length: 60}, (_, n) => `<div>Fact ${n} of the box</div>`).join('') + '<div>Stable release 3.15.3</div></aside>' + Array.from({length: 400}, (_, n) => `<p>Paragraph ${n} ${'text '.repeat(20)}</p>`).join('')"""


def test_what_is_left_out_above_is_told(site):
    """A long page said "Everything on the page", without its information box (found 31 December 2026)."""
    _, looked, found = use(site, LOOK, lambda: page(site, AROUND + "; scrollTo(0, 2600); 1"), ("look_at_tab", {"start_over": True}), ("look_at_tab", {"find": ["Stable release"]}))
    assert "Stable release" not in looked[1] and "stand above or between the lines listed here" in looked[1], looked[1][-600:]
    assert "Stable release 3.15.3" in found[1]


WRAPPED = """document.body.innerHTML = '<p style="font:16px monospace;width:30ch;line-height:14px">Rates: aaaa <a href="#a">weekdays</a> or <a href="#b">family discount</a></p>'; 1"""


def test_a_link_that_goes_on_in_the_next_line_is_listed(site):
    """The middle of its box lay on another link, so "family discount" was taken for covered (found 31 December 2026)."""
    _, looked, clicked = use(site, LOOK, lambda: page(site, WRAPPED), ("look_at_tab", {"start_over": True}), act(press("family discount")))
    assert "weekdays" in looked[1] and "family discount" in looked[1], looked[1]
    assert not clicked[0] and page(site, "location.hash") == ("#b")


def test_alt_and_left_goes_back(site):
    """It did nothing, so an AI that followed a broken link could not leave the error page (found 31 December 2026)."""
    _, broken, back = use(site, LOOK, lambda: page(site, "setTimeout(() => location.href = '/no-such-page', 0); 1"), lambda: time.sleep(1.5), LOOK,
                  act({"do": "key", "text": "alt+left"}))
    assert "404" in broken[1] and not back[0] and 'heading "Bookings"' in back[1], (broken[1], back[1])
    assert "no-such-page" not in page(site, "location.href")


@pytest.mark.parametrize("way", ["plain", "moving", "looks"])
def test_what_came_and_went_during_a_wait_is_told(site, way):
    """A status page names each step for a moment. The AI hears about all of them, also those between two waits, but not about each tick of a clock."""
    page_now = """document.body.innerHTML = '<p>Status: <b id=s>received</b></p><p>Updated <i id=c>0</i> s ago</p><input aria-label=Note id=f>';
        const all = ['sorted', 'held, address unreadable', 'label replaced', 'out for delivery', 'delivered']; let k = 0, c = 0;
        setInterval(() => { document.getElementById('c').textContent = ++c; document.getElementById('f').value = 'typed ' + c; }, 300);
        setInterval(() => { if (k < all.length) document.getElementById('s').textContent = all[k++]; }, 1500); 1"""
    told = use(site, LOOK, lambda: page(site, page_now), LOOK, *(
        [act({"do": "wait", "amount": 3.5}, {"do": "look"}, {"do": "wait", "amount": 3.5}, {"do": "look"}, {"do": "wait", "amount": 2}, moving=True)] if way == "looks"
        else [act({"do": "wait", "amount": 4}, moving=way == "moving"), lambda: time.sleep(2.5), act({"do": "wait", "amount": 2}, moving=way == "moving")]), LOOK)
    words = "\n".join(a[1] for a in told[2:] if isinstance(a, tuple))
    for status in ("sorted", "held, address unreadable", "label replaced", "out for delivery", "delivered"):
        assert f'"Status: {status}"' in words, status
    assert words.count("Updated") < 14 and "Came and went" in words
    assert not any("typed" in line for line in words.splitlines() if line.startswith("Came and went"))


def test_a_wait_that_was_cut_short_says_so(site, monkeypatch):
    monkeypatch.setattr(web, "LONGEST_WAIT", 1.0)
    assert "waited only 1 seconds" in use(site, LOOK, act({"do": "wait", "amount": 30}))[1][1]


SHOP = """document.head.insertAdjacentHTML('beforeend', '<style>button{padding:10px 16px}button:focus{outline:3px solid #36f}input{border:1px solid #888}</style>');
    document.body.innerHTML = '<h1>Trips</h1><div id=out></div><input aria-label=Name id=f><button id=go>Reserve</button><p>Every hour from the north pier. <span id=s style="display:inline-block;width:30px;height:30px"></span></p><p>Bring a jacket.</p>';
    document.getElementById('go').onclick = () => { ACTION }; 1"""


@pytest.mark.parametrize("action, seen", [
    ("out.innerHTML = '<h2>Booked</h2><p>Your code is BT-4471.</p>'", False),                                        # the rest only moved down, and the button got an outline
    ("out.innerHTML = '<h2>Booked</h2><p>Your code is BT-4471.</p>'; s.style.background = '#c00'", True),           # a mark without words appeared in what moved
    ("f.style.border = '3px solid red'", True),                                                                     # a field marked as wrong
    ("go.style.background = 'green'", True),
    ("s.style.background = '#c00'", True)])
def test_what_only_moved_is_no_news_but_a_mark_without_words_is(site, action, seen):
    action = "const [out, s, f, go] = ['out', 's', 'f', 'go'].map(i => document.getElementById(i)); " + action
    told = use(site, LOOK, lambda: page(site, SHOP.replace("ACTION", action)), ("look_at_tab", {"start_over": True}), act({"do": "click", "name": "Reserve"}))[-1]
    assert ("without readable text" in told[1]) == seen, told[1]


def test_the_next_entry_is_told_with_what_it_has_in_common(site):
    """Two requests in a row with the same item: left out, the second one would seem to have none."""
    cards = """const all = [['R-1', 'Mug', 'broken', '3'], ['R-2', 'Mug', 'late', '9'], ['R-3', 'Mug', 'late', '12']]; let k = 0;
        document.body.innerHTML = '<div id=c></div><button id=ok>Approve</button><p>Rules of the desk</p>'; const c = document.getElementById('c');
        const show = () => c.innerHTML = ['Number', 'Item', 'Reason', 'Days'].map((n, i) => `<p>${n}: ${all[k][i]}</p>`).join(''); show(); document.getElementById('ok').onclick = () => { k++; show(); }; 1"""
    told = use(site, LOOK, lambda: page(site, cards), ("look_at_tab", {"start_over": True}), *[act({"do": "click", "name": "Approve"})] * 2)
    assert all(f'"{w}"' in told[-2][1] for w in ("Number: R-2", "Item: Mug", "Reason: late", "Days: 9"))
    assert all(f'"{w}"' in told[-1][1] for w in ("Number: R-3", "Item: Mug", "Reason: late", "Days: 12"))
