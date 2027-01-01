"""The checking mode, on a small library app that exists twice: with planted faults (?bugs) and without. The one without has many things that
a careless check takes for faults, and there nothing may be claimed."""

import asyncio
import json

import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview import browser, checks, control, page
from changeview.cli import main, mcp_config
from changeview.web import BASICS, NAMES, OVERVIEW, build_web_server

import test_security
from test_control import open_desk

SITE = r"""<!doctype html><meta charset=utf-8><title>Library desk</title><style>
body{margin:0;font:16px Arial;background:#fff}header{position:sticky;top:0;background:#eef;padding:8px;z-index:5}nav a{margin-right:14px}main{padding:12px}
button{font:16px Arial;padding:6px 12px;cursor:pointer}.grid{display:grid;grid-template-columns:repeat(4,220px);gap:12px}.card{border:1px solid #ccc;padding:10px;position:relative}
.card h3{margin:4px 0;font-size:18px}.badge{position:absolute;top:-8px;right:-8px;background:#fc0;border-radius:9px;padding:2px 6px}.end{text-align:right}
.bin{display:inline-block;width:22px;height:22px;background:#c33;cursor:pointer}.pic{width:60px;height:40px}.stack a{display:inline-block;width:34px;height:34px;border-radius:17px;background:#7ac;margin-left:-10px}
.star{background:none;border:0;font-size:22px;color:#bbb}.star.on{color:#d90}.bar{position:relative;width:300px;height:8px;background:#ccc;margin:14px}.knob{position:absolute;top:-6px;width:20px;height:20px;border-radius:10px;background:#36c;cursor:pointer}
.say{display:flex}.say.me{justify-content:flex-end}.short{width:120px;overflow:hidden;white-space:nowrap}td,th{padding:4px 14px;text-align:left}th{cursor:pointer}</style>
<header><nav><a href="#/">Books</a><a href="#/visit" id=visit>Opening hours</a><a href="#/events" id=events>Events</a><a href="#/loans">Loans</a></nav></header><main id=m></main>
<script>
const B=location.search.includes('bugs'), $=s=>document.querySelector(s), books=[['River Stones','Ada Holm',12.5,1998],['Autumn Light','Bo Quist',7.25,2011],['The Glass Harbour','Cy Marsh',30,987],['Winter River','Di Falk',4.75,2020],
 ['Copper Moon','Ed Lunt',18,2003],['Night Garden','Flo Reeve',9.99,1975],['Stone Garden','Gus Abel',22.4,2016],['Paper Boats','Ida North',101,1964]];
if(B)events.href='#/visit';
let order='',word='',kind='',low=0,high=120,count=1,saved=0;
const cards=()=>{let l=books.slice();if(word){const w=word.toLowerCase().split(/\s+/);l=l.filter(b=>w[B?'some':'every'](x=>b[0].toLowerCase().includes(x)))}
 if(kind&&!B)l=l.filter(b=>b[3]>2000);if(!B)l=l.filter(b=>b[2]>=low&&b[2]<=high);
 const s={'Title: A to Z':(a,b)=>a[0].replace('The ','').localeCompare(b[0].replace('The ','')),'Price: low to high':(a,b)=>a[2]-b[2],'Price: high to low':(a,b)=>b[2]-a[2]}[order];if(s)l.sort((a,b)=>B&&order!='Title: A to Z'?-s(a,b):s(a,b));
 $('#grid').innerHTML=l.map((b,i)=>`<div class=card>${i==1?'<span class=badge>New</span>':''}<h3 class="${B&&i%3==2?'end':''}">${b[0]}</h3><div>${b[1]}</div><b>€ ${b[2].toFixed(2).replace('.',',')}</b> <button class=more>Read more</button></div>`).join('');
 document.querySelectorAll('.more').forEach((e,i)=>e.onclick=()=>{location.hash='#/book/'+i})};
const pages={'':()=>{m.innerHTML=`<h1>Books</h1><img class=pic alt="Reading room" src="${B?'missing.png':'data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2260%22 height=%2240%22><rect width=%2260%22 height=%2240%22 fill=%22teal%22/></svg>'}">
 <label>Order <select id=order><option>Choose<option>Title: A to Z<option>Price: low to high<option>Price: high to low</select></label>
 <label>Find <input id=q></label><button id=go>Go</button> <label><input type=checkbox id=kind> After 2000</label>
 <div class=bar id=bar><span class=knob role=slider tabindex=0 aria-label="Highest price" aria-valuemin=0 aria-valuemax=120></span><span class=knob role=slider tabindex=0 aria-label="Lowest price" aria-valuemin=0 aria-valuemax=120></span></div>
 <div class=stack><a href="#/m/1" title=Ann></a><a href="#/m/2" title=Ben></a><a href="#/m/3" title=Cas></a></div><div id=grid class=grid></div>
 <p>${B?'Members since: NaN':'A lesson about NaN and undefined values in programs starts on Monday.'}</p><p style="color:${B?'#fdfdfd':'#222'}">Closed on public holidays</p><div class=short style="${B?'':'text-overflow:ellipsis'}">A very long line of words about the reading room</div>`;
 const knobs=[...document.querySelectorAll('.knob')],put=()=>{[high,low].forEach((v,i)=>{knobs[i].style.left=v/120*280+'px';knobs[i].setAttribute('aria-valuenow',v)});cards()};put();
 knobs.forEach((k,i)=>{k.onkeydown=e=>{const d={ArrowRight:1,ArrowLeft:-1}[e.key]||0;if(i)low+=d;else high+=d;put()};k.onmousedown=()=>{onmousemove=e=>{const v=Math.max(0,Math.min(120,Math.round((e.clientX-bar.getBoundingClientRect().left-10)/280*120)));if(i)low=v;else high=v;put()};onmouseup=()=>onmousemove=null}});
 $('#order').onchange=e=>{order=e.target.value;cards()};go.onclick=()=>{word=q.value;setTimeout(cards,B?0:700)};$('#kind').onchange=e=>{kind=e.target.checked;cards()}},
visit:()=>{m.innerHTML='<h1>Opening hours</h1><p>Every day from 9 to 17.</p>'},events:()=>{m.innerHTML='<h1>Events</h1><p>Poetry night on Friday.</p>'},
loans:()=>{const rows=[['Winter River',3,'2026-11-02'],['Night Garden',12,'2026-01-20'],['Paper Boats',7,'2025-12-30'],['Copper Moon',25,'2026-06-11']];
 m.innerHTML=`<h1>Loans</h1><table><thead><tr><th>Title</th><th>Days left</th><th>Due</th></tr></thead><tbody id=rows></tbody></table><div class="say"><span>Is it in?</span></div><div class="say me"><span>Yes, today</span></div><div class="say"><span>Thanks</span></div><div class="say"><span>Bye</span></div>
 <button id=keep>Save list</button> <button id=copy>Copy link</button>`;const draw=()=>rows_.innerHTML=rows.map((r,i)=>`<tr><td>${r[0]}</td><td>${r[1]}</td><td>${r[2]}</td><td><span class=bin id=bin${i}></span></td></tr>`).join(''),rows_=$('#rows');draw();
 let up=1;document.querySelectorAll('th').forEach((h,c)=>h.onclick=()=>{rows.sort((a,b)=>up*(B||c!=1?String(a[c]).localeCompare(String(b[c])):a[c]-b[c]));up=-up;draw();bins()});
 const bins=()=>document.querySelectorAll('.bin').forEach((b,i)=>b.onclick=()=>{if(!B){rows.splice(i,1);draw();bins()}});bins();
 keep.onclick=()=>B?fetch('save',{method:'POST'}):setTimeout(()=>keep.textContent='Saved',600);copy.onclick=()=>{try{navigator.clipboard.writeText('x').catch(()=>0)}catch{}}},
book:()=>{m.innerHTML=`<h1>One book</h1><div><button id=less aria-label="One less">-</button><input id=n type=number min=1 max=5 value=1 style="width:50px"><button id=more1 aria-label="One more">+</button></div><p>
 <button id=lend>Borrow this</button><button id=wish style="${B?'margin-left:-60px':''}">Put on my list</button> <button class=star id=star aria-label=Favourite>&#9733;</button></p><p id=out></p><div style="position:relative">Shelf 14<div style="position:absolute;inset:0"></div></div><a href="#/book/0">This book</a>`;
 less.onclick=()=>n.value=Math.max(1,n.value-1);more1.onclick=()=>{if(!B)n.value=Math.min(5,+n.value+1)};star.onclick=()=>star.classList.toggle('on');lend.onclick=()=>{out.textContent='Borrowed '+n.value;setTimeout(()=>out.textContent='',B?1500:2500)};wish.onclick=()=>out.textContent='On your list'}};
onhashchange=()=>{(pages[location.hash.split('/')[1]||'']||pages['visit'])()};onhashchange();</script>"""


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Library desk")


def use(desk, bugs, *calls, checking=True, html=None):
    """The answers to these calls, on a fresh page with or without faults."""
    port = desk["browser_port"]
    with browser.TabLink(browser.list_tabs(port)[0], port) as link:
        link._run(f"location.href = location.pathname + '{'?bugs' if bugs else '?fine'}#/'")
        link.listen(0.4)
        link.call("Page.reload")
        link.listen(0.8)
        if html:
            link._run(f"document.open(); document.write({json.dumps(html)}); document.close(); 1")
            link.listen(0.3)

    async def go():
        answers = []
        async with Client(build_web_server(port, checking=checking)) as client:
            for name, given in calls:
                reply = await client.call_tool(name, given)
                assert not reply.is_error, reply.content
                answers.append("\n".join(p.text for p in reply.content if p.type == "text"))
        return answers
    return asyncio.run(go())


LOOK, FINDINGS = ("look_at_tab", {}), ("findings", {})


def act(*steps):
    return "act_in_tab", {"steps": list(steps)}


def press(name, **more):
    return {"do": "click", "name": name, **more}


def fill(name, text):
    return {"do": "set", "name": name, "text": text}


def steps(answer):
    """What was said of each step."""
    said = [line.split(". ", 1)[1] for line in answer.split("\n") if line[:1].isdigit() and ". " in line[:4]]
    return said or [answer.split("\n")[0]]


# ---- the mode itself -----------------------------------------------------
def test_only_this_mode_has_the_extra_tool_and_text():
    async def go(checking):
        async with Client(build_web_server(checking=checking)) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    plain, mode = asyncio.run(go(False)), asyncio.run(go(True))
    assert set(mode) - set(plain) == {"findings", "try_controls"} and all(mode[name] == plain[name] for name in plain)
    assert build_web_server().instructions == BASICS + NAMES + OVERVIEW
    assert build_web_server(checking=True).instructions == BASICS + NAMES + OVERVIEW + checks.CHECKING


def test_the_command_line_has_it():
    assert '"--check"' in mcp_config(None, False, web=True, check=True) and "--check" not in mcp_config(None, False, web=True)
    assert main(["mcp-config", "--check"]) != 0


def test_the_plain_mode_says_none_of_it(desk):
    said = "\n".join(use(desk, True, LOOK, act(press("Loans")), act(press("Save list")), checking=False))
    assert "->" not in said and "Measured" not in said and "Not tried" not in said and "(code: " not in said
    with browser.TabLink(browser.find_tab("Library desk", desk["browser_port"]), desk["browser_port"]) as link:
        assert link._run("document.querySelectorAll('[data-changeview-press]').length") == 0


# ---- with faults ---------------------------------------------------------
def test_what_can_be_measured_is_said_at_once(desk):
    said, = use(desk, True, LOOK)
    measured = said.split("Measured:")[1]
    for expected in ('"Opening hours" and "Events" lead to the same address', 'a picture did not load: "Reading room"', "of 8 like things, 6 have this text on the left",
                     '3 is the least): "Closed on public holidays" 1.0', 'cut off after "A very long line": the text "A very long line of words about the reading room"',
                     'shows "Members since: NaN"'):
        assert expected in measured, said
    assert measured.count("\n- ") == 6, measured


def test_an_order_that_does_not_fit_its_name_is_said(desk):
    _, said = use(desk, True, LOOK, act(fill("Order", "Price: low to high"), fill("Order", "Price: high to low"), fill("Order", "Title: A to Z")))
    one, two, three = steps(said)
    assert 'runs from high to low, though "Price: low to high" was chosen: € 101,00, € 30,00' in one and "runs from low to high, though" in two and "runs in that order" in three


def test_a_search_says_how_many_have_all_the_words(desk):
    said = steps(use(desk, True, LOOK, act(fill("Find", "stone garden"), press("Go")))[1])
    assert "1 of the 3 things listed has all the words" in said[1], said


def test_a_filter_and_a_slider_without_effect(desk):
    said = steps(use(desk, True, LOOK, act(fill("After 2000", "on"), fill("Highest price", "20")))[1])
    assert "the list of 8 things stayed the same" in said[0] and "stayed the same" in said[1] and "the sliders say 0 to 20, and 3 of 8" in said[1], said


def test_things_that_do_nothing_are_named_and_listed_again(desk):
    answers = use(desk, True, LOOK, act(press("Loans"), press("unnamed 1"), press("Save list"), press("Days left"), press("Days left")), act(press("Books"), press("Read more", which=1), press("One more")), FINDINGS)
    first, second, last = steps(answers[1]), steps(answers[2]), answers[3]
    assert "nothing changed" in first[1] and "sent a request to the website (POST /save, answer 501)" in first[2], first
    assert "in order as text, not as numbers" in first[3] + first[4], first
    assert "nothing changed: the number beside it is still 1" in second[2] and "lowest" not in second[2], second
    assert '"Borrow this" and "Put on my list" lie partly over each other' in answers[2]
    assert 'button "One less"' in answers[2] or 'button "One less"' in last
    for expected in ("(code: bin0)", "Save list", 'button "One more" (the number', "Not tried: ", "as text, not as numbers"):
        assert expected in last, last
    assert '"Loans" led' not in last, last     # it led where its name says


def test_a_link_says_where_it_led(desk):
    said = steps(use(desk, True, LOOK, act(press("Events"), press("Opening hours")))[1])
    assert 'went to' in said[0] and "#/visit" in said[0] and '"Opening hours"' in said[0]
    assert "nothing changed: this link leads to the page you are on" in said[1], said


# ---- without faults: nothing may be claimed ------------------------------
def test_nothing_is_measured_on_a_page_without_faults(desk):
    answers = use(desk, False, LOOK, act(press("Loans"), press("Books"), press("Read more", which=1)))
    assert all("Measured" not in a for a in answers), answers


def test_what_works_is_said_to_work(desk):
    answers = use(desk, False, LOOK, act(fill("Order", "Price: low to high"), fill("Order", "Price: high to low"), fill("Order", "Title: A to Z"), fill("Find", "stone garden"), press("Go")),
                  act(fill("Find", ""), press("Go"), fill("After 2000", "on"), fill("After 2000", "off"), fill("Highest price", "20")),
                  act(press("Loans"), press("unnamed 1"), press("Save list"), press("Days left"), press("Days left"), press("Due"), press("Events")), FINDINGS)
    first, second, third, last = steps(answers[1]), steps(answers[2]), steps(answers[3]), answers[4]
    assert all("the list runs in that order" in s for s in first[:3]), first
    assert "from 8 to 1 things" in first[4] and "words" not in first[4], first          # it answers only after 0.7 seconds
    assert "from 8 to 4" in second[2] and "from 4 to 8" in second[3] and "from 8 to 5" in second[4] and "outside" not in second[4], second
    assert "from 4 to 3 things" in third[1] and "Saved" in third[2], third
    assert "runs low to high" in third[3] and "runs high to low" in third[4] and "old to new" in third[5] and '"Events"' in third[6], third
    assert "Nothing changed" not in last and "Measured" not in last and "Order, search" not in last, last


def test_right_to_do_nothing_is_said_with_its_reason(desk):
    said = steps(use(desk, False, LOOK, act(press("Read more", which=1)), act(press("One less"), press("One more"), press("Favourite"), press("This book"), press("Borrow this"), press("One less"), press("One less")))[2])
    assert "still 1, its lowest" in said[0] and "nothing changed" not in said[1] and "looks different itself" in said[2] and "leads to the page you are on" in said[3], said
    assert 'new: "Borrowed 2"' in said[4], said


def test_words_under_something_see_through_are_read(desk):
    assert '"Shelf 14"' in use(desk, False, LOOK, act(press("Read more", which=1)))[1]


def test_a_key_that_does_nothing_is_noted(desk):
    said, last = use(desk, False, LOOK, act({"do": "key", "text": "escape"}), FINDINGS)[1:]
    assert "pressed escape -> nothing changed" in said and "pressed escape" in last


# ---- the parts -----------------------------------------------------------
def test_the_start_page_is_one_page_however_its_address_is_written():
    assert len({checks.place(f"http://a.test{end}") for end in ("", "/", "/#", "/#/", "/?v=2", "/?v=2#/")}) == 1
    assert checks.place("http://a.test/#/bike/3") == checks.place("http://a.test/#/bike/14") != checks.place("http://a.test/#/")


@pytest.mark.parametrize("text, number", [("$1,299.00", 1299), ("1.299,00 €", 1299), ("€ 12,5", 12.5), ("12.50", 12.5), ("1,299", 1299), ("CHF 1'250.50", 1250.5), ("free", None), ("-3", -3), ("1.234.567", 1234567)])
def test_numbers_are_read_in_both_ways_of_writing(text, number):
    assert checks.number_in(text) == number


def a_list(*rows, heads=()):
    items = [{"text": " ".join(r.values()), "x": 0, "y": 40 * n, "cols": r} for n, r in enumerate(rows)]
    return {"items": items, "common": list(rows[0]), "title": next(iter(rows[0])), "heads": list(heads)}


def test_an_order_is_only_judged_when_it_is_certain():
    cards = a_list(*({"H3.name": n, "B.price": p, "I.note": s} for n, p, s in (("Cat", "$9", "4 left"), ("Ant", "$20", "9 left"), ("Bee", "$100", "1 left"))))
    assert checks.order_note("Price ascending", cards) == ("the list runs in that order", True)
    assert not checks.order_note("Price descending", cards)[1]
    assert "in neither direction" in checks.order_note("Name (A-Z)", cards)[0]
    for unknown in ("Rating: high to low", "Best match", "Newest first", "Most popular", "Size (low - high)"):       # nothing on the page shows these
        assert checks.order_note(unknown, cards) == ("", True)
    names = a_list(*({"H3.name": n} for n in ("The apple", "Éclair", "eel 2", "Eel 10")))
    assert checks.order_note("A - Z", names)[1]


def test_a_sale_price_beside_the_old_one_does_not_count_as_disorder():
    cards = a_list(*({"H3.name": n, "S.old": o, "B.now": p} for n, o, p in (("Cat", "$90", "$9"), ("Ant", "$30", "$20"), ("Bee", "$50", "$41"))))
    assert checks.order_note("Price: low to high", cards) == ("the list runs in that order", True)


def test_the_scripts_of_the_plain_mode_are_not_changed_by_it():
    assert page.MARKED not in page.READ and page.MARKED not in page.FIND
    for script in (page.READ, page.FIND):
        assert page.for_checking(script).count(page.MARKED) == 1


# The panel with the filters is a list too, longer than what it filters, and shows the slider's own number
PANEL = """<!doctype html><title>Library desk</title><style>body{font:16px sans-serif;margin:20px}li{height:26px}#panel{float:left;width:340px}#all{margin-left:380px}#all li{height:80px}</style>
<h1>Seeds</h1><ul id=panel><li>Up to <b id=now>90</b> <input type=range id=most aria-label="Most days" min=0 max=100 value=90></li>
<li><input id=words aria-label="Words"> <button id=go>Look up</button> <button id=all_of_them>Clear</button></li>
<li>Sown in spring</li><li>Sown in summer</li><li>Sown in autumn</li><li>For pots</li><li>For beds</li><li>For shade</li><li>For sun</li></ul><ul id=all></ul>
<script>{ const has = ['Red bean', 'Red beet', 'Green pea', 'White radish', 'Black bean'], $ = s => document.getElementById(s);
const show = w => $('all').innerHTML = has.filter(t => w.split(' ').some(p => t.toLowerCase().includes(p))).map(t => `<li><h3>${t}</h3><p>Sold by weight</p></li>`).join('');
show(''); most.oninput = () => now.textContent = most.value; go.onclick = () => { show(words.value); now.textContent = 100; words.value = ''; }; all_of_them.onclick = () => { show(''); words.value = ''; }; }</script>"""


def test_the_list_meant_is_not_the_panel_with_the_filters(desk):
    said = use(desk, True, LOOK, act(fill("Most days", "30")), act(fill("Words", "red bean"), press("Look up")), act(press("Clear")), html=PANEL)
    slid, found, cleared = steps(said[1])[0], steps(said[2])[1], steps(said[3])[0]
    assert "the list of 5 things stayed the same" in slid, said[1]
    assert "the list went from 5 to 3 things" in found and '1 of the 3 things listed has all the words ("red" in 2, "bean" in 2)' in found, said[2]
    assert "the list went from 3 to 5 things" in cleared and "words" not in cleared and "do not show" not in cleared, said[3]


def test_a_search_is_over_when_it_was_judged_or_changed_nothing_in_the_list(desk):
    """Looking for a word that all have leaves the list as it is. What a later button does to the list has nothing to do with that word."""
    html = PANEL.replace("'Red bean', 'Red beet', 'Green pea', 'White radish', 'Black bean'", "'Red bean', 'Red beet', 'Red pea', 'Red radish', 'Red onion'").replace("show('');", "show('bee pea oni');", 1).replace("words.value = ''; }; all", "words.value = ''; all.title = 'Looked up'; h.textContent = 'Found'; }; all").replace("<h1>", "<h1 id=h>").replace("all_of_them.onclick = () => { show('')", "all_of_them.onclick = () => { all.innerHTML = all.innerHTML.replace('Red pea', 'White radish') + '<li><h3>Leek</h3><p>Sold by weight</p></li>'")
    said = use(desk, True, LOOK, act(fill("Words", "bee pea oni"), press("Look up"), press("Clear")), html=html)[1]
    assert "the list went from 3 to 4 things" in steps(said)[2] and "all the words" not in " ".join(steps(said)), said


# ---- a wrong fact is worse than none -------------------------------------
def page_of(body, style="", script=""):
    return f"<!doctype html><meta charset=utf-8><title>Library desk</title><style>body{{margin:20px;font:16px/1.4 Arial;background:#fff;color:#222}}{style}</style>{body}<script>{{{script}}}</script>"


def test_what_is_typed_into_another_field_is_no_search(desk):
    html = page_of("<h1>Pay</h1><label>Card number <input id=card></label><button id=go>Pay</button><ul id=l><li><h3>Lamp</h3><p>Two</p></li><li><h3>Chair</h3><p>One</p></li><li><h3>Desk</h3><p>One</p></li></ul>",
                   script="go.onclick = () => l.children[0].remove()")
    said, last = use(desk, True, LOOK, act(fill("Card number", "1234567812345678"), press("Pay")), FINDINGS, html=html)[1:]
    assert "the list went from 3 to 2 things" in said and "do not show" not in said + last and "searched" not in said + last, said + last


SHELF = [("Lamp", "Ann Berg", "Oak"), ("Chair", "Ben Dahl", "Pine"), ("Desk", "Ann Berg", "Ash"), ("Stool", "Cas Berg", "Oak")]


@pytest.mark.parametrize("card, told", [
    ("<li><h3>{0}</h3><p>{1}</p></li>", ""),
    ("<li title='by {1}'><h3>{0}</h3><p>{2}</p></li>", ""),            # not to be seen, but it belongs to the thing
    ("<h3>{0}</h3><p>{2}</p><i>by {1}</i>", ""),                       # its parts lie side by side
    ("<li><h3>{0}</h3><ul><li>new {2}</li><li>old {2}</li><li>worn {2}</li><li>dyed {2}</li></ul><p>{1}</p></li>", ""),
    ("<li><h3>{0}</h3><p>{2}</p></li>", '3 of the 3 things listed do not show the word "berg"')])
def test_a_word_in_another_part_of_a_card_is_not_missed(desk, card, told):
    shelf = json.dumps([card.format(*s) for s in SHELF])
    html = page_of("<h1>Shelf</h1><label>Search <input id=w></label><button id=go>Go</button><ul id=l></ul>",
                   script=f"const all = {shelf}; l.innerHTML = all.join(''); go.onclick = () => l.innerHTML = all.filter((t, i) => i != 1).join('')")
    said, last = use(desk, True, LOOK, act(fill("Search", "Berg"), press("Go")), FINDINGS, html=html)[1:]
    assert ("things listed" in said + last) == bool(told) and told in said, said


def test_words_of_a_search_field():
    for name in ("Search", "Look up", "Find a book", "q", "Suchen"):
        assert checks.SEARCH_BUTTON.search(name)
    for name in ("Research", "Go", "Card number", "Queue", "Refind"):
        assert not checks.SEARCH_BUTTON.search(name)


# ---- what no text can tell -----------------------------------------------
FAULTS = page_of("""<h1>Seeds</h1><button class=v>Order seeds</button><button class=o><span>Ask a gardener</span></button><button onmouseover="this.style.color='#264'" onmouseout="this.style.color=''">By script</button>
<ul><li><a href="#x">Seed swaps</a></li></ul><p class=msg>The date you chose lies in the past, choose another one</p><div class=half>Beans need warm soil and should not be sown before the middle of May in most places.</div>
<div class=card><h3>Heirloom tomatoes from the south</h3><p>12 seeds</p></div><p role=alert class=dots>Your basket could not be saved, try again later</p><p style="color:#ccc">Pale words</p><p style="opacity:.3">Dimmed words</p>
<div style="background:#345;padding:6px"><span style="color:#456">Dark on dark</span></div><p style="margin-top:700px;color:oklch(0.9 0.02 90)">Pale and far below</p>""", """
button{font:inherit;padding:8px 14px;border:0;background:#264;color:#fff;margin:4px;transition:color .2s}.v:hover{color:transparent}.o:hover span{opacity:0}li{width:200px;list-style:none;padding:6px}li:hover{background:#024}li a,li a:hover{color:#013}
.msg{color:#a00;width:240px;height:22px;overflow:hidden}.half{height:32px;overflow:hidden;width:200px}.card{width:220px;overflow:hidden;border:1px solid #ccc;padding:8px}.card h3{white-space:nowrap}.dots{width:160px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}""")


def test_faint_and_cut_off_text_and_text_lost_under_the_mouse(desk):
    said, by_script, last = use(desk, True, LOOK, act(press("By script")), FINDINGS, html=FAULTS)
    for expected in ("The date you chose lies in the past, choose another one", "Beans need warm soil and", "Heirloom tomatoes from the south", "Your basket could not be saved, try again later"):
        assert f'the text "{expected}' in said, said
    for expected in ('"Pale words" 1.6', '"Dimmed words"', '"Dark on dark"', '"Pale and far below"'):
        assert expected in said, said
    for expected in ("Order seeds", "Ask a gardener", "Seed swaps"):
        assert f'unreadable with the mouse over it: "{expected}"' in said, said
    assert 'mouse over it: "By script"' in by_script and "Order seeds" not in by_script, by_script       # each fact once
    assert last.count("mouse over it") == 4, last
    looks = "[...document.querySelectorAll('*')].map(e => e.outerHTML.length + getComputedStyle(e).color + getComputedStyle(e).opacity + getComputedStyle(e).backgroundColor).join()"
    port = desk["browser_port"]
    with browser.TabLink(browser.list_tabs(port)[0], port) as link:      # looking so leaves nothing behind
        link.call("Input.dispatchMouseEvent", type="mouseMoved", x=1000, y=700)
        link.listen(0.5)
        before = link._run(looks)
        assert len(checks.hover(link, checks.Notebook())) == 3 and link._run(looks) == before


TRICKY = r"""<!doctype html><html lang=en style="color-scheme:light dark"><meta charset=utf-8><title>Library desk</title><style>
body{margin:0;font:16px/1.4 Arial;background:#11151c;color:#e8ecf2}main{padding:20px}h1,h2{margin:8px 0}
.hero{position:relative;height:120px;background:#fff}.hero svg{position:absolute;inset:0;width:100%;height:120px}.hero p{position:absolute;left:20px;top:30px;color:#fff;font-size:28px;margin:0}
.grad{background:linear-gradient(90deg,#fff,#123);color:#fff;padding:10px;text-align:right}.shadow{color:#fff;text-shadow:0 0 4px #000;background:#fff}
button{font:inherit;padding:8px 16px;border:1px solid #55657d;background:#1d2633;color:#e8ecf2;cursor:pointer;margin:4px}button:disabled{color:#3a4454;cursor:default}
.fill{position:relative;overflow:hidden;background:#fff;color:#111;z-index:0;transition:color .3s}.fill::before{content:'';position:absolute;inset:0;background:#0a58ca;transform:scaleX(0);transform-origin:left;transition:transform .3s;z-index:-1}.fill:hover{color:#fff}.fill:hover::before{transform:scaleX(1)}
.inv{background:#fff;color:#0a58ca;transition:all .25s}.inv:hover{background:#0a58ca;color:#fff}.swap .b{display:none}.swap:hover .a{display:none}.swap:hover .b{display:inline}
.icon:hover .t{visibility:hidden}.icon:hover{background:#0a58ca url('data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2220%22 height=%2220%22><circle cx=%2210%22 cy=%2210%22 r=%228%22 fill=%22white%22/></svg>') center no-repeat}
li.m:hover{background:#fff}li.m:hover a{color:#111}li.m a{color:#e8ecf2;padding:6px}li.m{padding:6px;list-style:none;width:160px}li.n:hover{background:#fff}li.n:hover a:hover{color:#111!important}
.dots{width:180px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.car{display:flex;gap:12px;width:500px;overflow:hidden}.car div{flex:0 0 180px;background:#1d2633;padding:10px;white-space:nowrap}
.fold{max-height:50px;overflow:hidden;width:260px}.fade{max-height:52px;overflow:hidden;width:260px;position:relative}.fade::after{content:'';position:absolute;left:0;right:0;bottom:0;height:30px;background-image:linear-gradient(transparent,#11151c)}
.clamp{width:220px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}
input{font:inherit;background:#1d2633;color:#e8ecf2;border:1px solid #55657d;padding:6px}input::placeholder{color:#4c586b}.badge{position:relative;display:inline-block}.badge i{position:absolute;top:-8px;right:-14px;background:#c22;color:#fff;border-radius:9px;padding:0 6px;font:12px Arial}
.mut{color:#8794a8}.line{height:22px;overflow:hidden;width:400px}.tight{line-height:1;overflow:hidden;font-size:26px}.glass{background:rgba(255,255,255,.08);padding:8px}.ok{background:oklch(0.3 0.1 250);color:oklch(0.95 0.02 250);padding:8px}.off{opacity:.3}
.scroll{height:60px;overflow:auto;width:260px}.mq{overflow:hidden;width:260px;white-space:nowrap}.mq span{display:inline-block;animation:mq 9s linear infinite}@keyframes mq{to{transform:translateX(-100%)}}
.hiddenmsg{background:#11151c;color:#12161d}</style><main><h1>Harbour tours</h1>
<div class=hero><svg viewBox="0 0 10 1" preserveAspectRatio=none><rect width=10 height=1 fill=#0b3a5c /></svg><p>Boats leave every hour</p></div>
<div class=grad>White on a gradient</div><div class=shadow>White with a shadow</div>
<p class=mut>Muted, but readable text</p><div class=glass>On see-through glass</div><div class=ok>Another way to write colours</div>
<p><button disabled>Sold out today</button><button class=fill>Slide fill</button><button class=inv>Invert</button><button class=swap><span class=a>Following</span><span class=b>Unfollow now</span></button><button class=icon><span class=t>Turns to icon</span></button><span class="chip disabled off">Not available</span></p>
<ul><li class=m><a href="#a">Timetable</a></li><li class=n><a href="#b" style="padding:6px;color:#e8ecf2">Prices</a></li></ul>
<div class=dots title="Departures from the old harbour bridge">Departures from the old harbour bridge</div><a href="#c" class=dots style="display:block;color:#9cf">A long link to the page about seals and seabirds</a>
<div class=car><div>Morning tour one</div><div>Midday tour with lunch</div><div>Evening tour with music</div><div>Night tour</div></div>
<div class=fold id=f>The boats are heated in winter and there is a small kitchen on board that serves soup, bread and hot drinks to everybody.</div><button aria-expanded=false>Read more</button>
<div class=fade>Seals can often be seen from the deck, mostly early in the morning when the harbour is still quiet and calm.</div>
<div class=clamp>The crew speaks five languages and is happy to tell about the harbour, its ships and its history.</div>
<span class=sr>Only for screen readers, a long hidden sentence</span><div class=line>One line that fits</div><div class=tight>Tight gyp line</div>
<label>Name <input placeholder="Your name"></label> <span class=badge>Basket<i>3</i></span>
<div class=scroll>This box scrolls. It holds a good deal of text about safety on board, life vests, children, dogs, bicycles and bad weather.</div>
<div class=mq><span>News: the evening tour now starts at eight, please be on time</span></div>
<p style="margin-top:300px">Far below</p><div style="position:relative;height:60px;background:#fff"><div style="position:absolute;inset:0;background:#123"></div><p style="position:relative;margin:0;padding:10px;color:#fff">White on a dark layer</p></div><footer class=mut>Harbour tours since 1981</footer></main></html>"""


def test_layouts_that_only_look_faulty_are_left_alone(desk):
    over = [{"do": "move", "name": name} for name in ("Slide fill", "Timetable", "Following", "Turns to icon")]
    answers = use(desk, False, LOOK, act(*over, {"do": "scroll", "name": "Far below"}), FINDINGS, html=TRICKY)
    assert all("Measured" not in a for a in answers), answers


def test_the_measure_of_contrast_is_the_one_of_check_tab():
    assert control.CONTRAST in control.CHECK and control.CONTRAST in checks.SURVEY and control.CONTRAST in checks.HOVER


# ---- what testers forget -------------------------------------------------
EDIT = page_of("<h1>My page</h1><p>Lives in <b id=town>Leeds</b></p><button id=edit>Edit</button><form id=f hidden><label>Town <input id=t></label><label>Rooms <input id=r type=number min=1 max=6 value=2></label><label>Email <input id=m></label><button>Save</button><button type=button id=no>Cancel</button></form>",
               script="edit.onclick = () => { f.hidden = false; t.value = town.textContent }; f.onsubmit = e => { e.preventDefault(); town.textContent = t.value; f.hidden = true }; no.onclick = () => { if (KEEPS) town.textContent = t.value; f.hidden = true }")


@pytest.mark.parametrize("keeps", [True, False])
def test_cancel_and_limits_are_proposed_once_and_watched(desk, keeps):
    look, opened, given_up, outside, saved, last = use(desk, True, LOOK, act(press("Edit")), act(fill("Town", "Bergen"), press("Cancel")), act(press("Edit"), fill("Rooms", "7")),
                                                       act(fill("Rooms", "3"), fill("Town", "Bergen"), press("Save")), FINDINGS, html=EDIT.replace("KEEPS", str(keeps).lower()))
    assert "To try" not in look and 'change something, then "Cancel": it must not be saved' in opened and 'letters) in "Rooms"; an address without its ending (name@example) in "Email": it must be refused' in opened, opened
    assert "To try" not in given_up + outside + saved, given_up + outside + saved
    assert ('"Bergen" stands on the page, though it was typed and then given up with "Cancel"' in given_up) == keeps, given_up
    assert "7 is outside its 1 to 6" in outside and "given up" not in saved, outside + saved         # typed again and saved, it belongs there
    assert 'an address without its ending (name@example) in "Email"' in last and "a change, then" not in last, last


def test_values_that_a_field_should_refuse():
    field = {"mail": False, "numeric": True, "digits": 16, "letters": 0, "min": None, "max": None, "from": None, "to": None}
    assert checks.outside_of(field, "1234 5678 1234 5678 9") and checks.outside_of(field, "abc") and not checks.outside_of(field, "1234 5678 1234 5678")
    field |= {"digits": 0, "min": 1, "max": 6}
    assert checks.outside_of(field, "7") and checks.outside_of(field, "0") and not checks.outside_of(field, "6")
    assert checks.outside_of(field | {"mail": True}, "abc") and not checks.outside_of(field | {"mail": True}, "a@b.test")


# ---- what it costs, and what must stay secret ----------------------------
def test_nothing_is_said_twice_or_in_vain(desk):
    look, stayed, again, moved = use(desk, True, LOOK, act(press("Loans"), {"do": "look"}, {"do": "look"}, {"do": "key", "text": "escape"}), LOOK, act(press("Books")))
    assert "2. pressed escape -> nothing changed" in stayed, stayed          # the ring around the link that has the cursor is no result
    assert "Everything else on the page" not in stayed + moved and "Nothing new in the look after action 1." in stayed, stayed
    assert len(again.split("\n")) == 1 and "Measured" not in again + moved, again + moved


def test_a_secret_is_never_told(desk):
    html = page_of('<h1>Sign in</h1><form><label>Password <input type=password id=p value="hunter2xx"></label><label>Code <input autocomplete=one-time-code id=c value="918273"></label><button type=button>+</button><button type=button id=no>Cancel</button></form><p id=o></p>', script="no.onclick = () => o.textContent = 'Bye'")
    answers = use(desk, True, LOOK, act(fill("Password", "swordfish9"), fill("Code", "555666"), press("+"), press("Cancel")), FINDINGS, html=html)
    assert not any(word in a for a in answers for word in ("hunter2", "918273", "swordfish", "555666")), answers


def test_the_plain_mode_runs_nothing_of_this(desk, monkeypatch):
    asked, real = [], browser.TabLink._call
    monkeypatch.setattr(browser.TabLink, "_call", lambda self, method, seconds, given: (asked.append((method, str(given.get("expression", "")))), real(self, method, seconds, given))[1])
    use(desk, True, LOOK, act(press("Loans")), checking=False)
    words = " ".join(script for _, script in asked)
    assert asked and "changeview hover" not in words and page.MARKED not in words and "changeview list" not in words
    assert not {method for method, _ in asked} & {"CSS.enable", "DOM.enable"}      # Network only tells when a page is done


def test_a_long_card_is_not_judged_by_its_beginning(desk):
    cards = "".join(f"<li><h3>{name}</h3><p>{'words ' * 300}</p><p>by Ann Berg</p></li>" for name in ("Lamp", "Chair", "Desk", "Stool"))
    html = page_of(f"<h1>Shelf</h1><label>Search <input id=w></label><button id=go>Go</button><ul id=l>{cards}</ul>", script="go.onclick = () => l.children[1].remove()")
    said = use(desk, True, LOOK, act(fill("Search", "Berg"), press("Go")), html=html)[1]
    assert "from 4 to 3 things" in said and "do not show" not in said, said


@pytest.fixture(scope="module")
def bank(tmp_path_factory):
    yield from open_desk(tmp_path_factory, test_security.PAGE, "Web desk")


@pytest.mark.parametrize("delay", [0, 0.02, 0.1, 0.4])
@pytest.mark.parametrize("next_one", [{"do": "type", "text": "secret"}, {"do": "click", "x": 100, "y": 60}, {"do": "set", "name": "Amount", "text": "500"}])
def test_measuring_gives_no_page_time_to_slip_in_another_site(bank, delay, next_one):
    port = bank["browser_port"]
    with browser.TabLink(browser.list_tabs(port)[0], port) as link:
        link._run("location.hostname = '127.0.0.1'")
        link.listen(1)
        link._run(f"amount.value = ''; amount.focus(); document.addEventListener('keydown', () => setTimeout(() => location.hostname = 'localhost', {900 + delay * 1000:.0f})); 1")

    async def go():
        async with Client(build_web_server(port, checking=True)) as client:
            await client.call_tool("look_at_tab", {})
            return "\n".join(p.text for p in (await client.call_tool("act_in_tab", {"steps": [{"do": "key", "text": "escape"}, next_one, next_one, next_one]})).content if p.type == "text")
    said = asyncio.run(go())
    with browser.TabLink(browser.list_tabs(port)[0], port) as link:
        link.listen(1)
        assert link._run("location.hostname") == "localhost" and link._run("amount.value") == "" and "Confirm" not in said.split("STOPPED")[-1][:60], said
    assert "STOPPED" in said and "another website" in said, said


LAID = page_of("""<style>nav a{position:relative;margin-right:30px}.on{position:absolute;right:-4px;top:0}.by{margin-left:6px}.box{width:120px}sup{font-size:10px}</style>
<nav><a href="#a">My visits<span class=COUNT>1</span></a><a href="#b">Prices</a></nav><div class=box>A longer text that <b>wraps around</b> over several lines here<sup>2</sup></div>
<form id=f><label>Note <input id=t maxlength=200></label><span id=left>200 characters left</span><button type=button id=wipe>Clear form</button></form><p>Open since 1998</p>
<script>t.oninput=()=>left.textContent=(200-t.value.length)+' characters left';wipe.onclick=()=>{f.reset();if(!KEEPS)t.oninput()}</script>""")


@pytest.mark.parametrize("faulty", [True, False])
def test_words_on_words_and_a_counter_that_was_not_cleared(desk, faulty):
    html = LAID.replace("COUNT", "on" if faulty else "by").replace("KEEPS", str(faulty).lower())
    look, cleared = use(desk, True, LOOK, act(fill("Note", "Sore knee"), press("Clear form")), html=html)
    assert ('"1" lies on top of "My visits"' in look) == faulty and look.count("lies on top") == faulty, look
    assert ('after "Clear form" the page says "191 characters left"' in cleared) == faulty, cleared


def test_the_checking_mode_really_changes_the_reading_script():
    """It replaces exact pieces of the script. When one was worded differently, every page became unreadable (31 December 2026)."""
    from changeview.page import READ, for_checking
    script = for_checking(READ)
    assert all(piece in script for piece in ("const aside =", "out[had].aside = more", "hides(top, e)")) and "data-" in script


def test_a_list_is_called_by_its_label_and_not_by_its_choices(desk):
    """The label stands around the list, so its own text holds every choice too: "Sort by NamePrice". And a choice that does nothing
    was answered with "nothing is listed" on a page that has no list at all."""
    html = page_of("<h1>Shelf</h1><label>Sort by <select><option>Name</option><option>Price</option></select></label>")
    said = use(desk, True, LOOK, ("try_controls", {}), html=html)[1]
    assert 'List "Sort by" (was "Name"):' in said and '"Price": no change was seen' in said, said
    assert "NamePrice" not in said and "nothing is listed" not in said, said
