"""What went wrong on six public websites on 25 December 2026, rebuilt on one local page. Each value is checked in the page itself."""

import pytest

pytest.importorskip("mcp")

from changeview import browser
from changeview.page import find

from test_control import open_desk
from test_web import LOOK, act, fill, page, press, use

ROWS = "".join(f"<tr><td>{n}.</td><td><a href='#lake{n}'>Lake {n}</a><sup><a href='#n'>[{n % 9}]</a></sup></td><td>{900 - n}</td></tr>" for n in range(1, 401))
MENU = "".join(f"<a href='#m{n}'>Topic {n}</a> " for n in range(1, 31))
SITE = f"""<!doctype html><title>Web desk</title><meta charset=utf-8><style>body{{margin:0;font:18px Arial;background:#fff}}
header{{position:sticky;top:0;background:#eee;z-index:5}}main{{padding:20px}}.skip{{position:absolute;left:-9999px}}.skip:focus{{left:0;top:0;z-index:9}}
.o{{position:relative;height:44px}}.o input{{position:absolute;opacity:0;width:44px;height:44px}}.o label{{position:absolute;left:55px;top:10px}}
.f input{{position:absolute;left:-999em}}.f label{{display:block;padding:10px;border:1px solid}}
.tiles{{position:relative;width:512px;height:384px}}.tiles img{{position:absolute;width:128px;height:128px}}</style>
<a class=skip href="#s" onclick="say('Skipped')">Skip to search</a>
<header>{MENU}<find-box></find-box></header><main><h1>Long desk</h1><p id=out>Nothing done yet</p>
<div id=body><div class=o><input type=radio name=q id=y onchange="say('Yes picked')"><label for=y>Yes, irregular</label></div>
<div class=o><input type=radio name=q id=n onchange="say('No picked')"><label for=n>No, regular</label></div>
<div class=f><input type=radio name=w id=w1 onchange="say('Week')"><label for=w1>7 days, large</label><input type=radio name=w id=w2 onchange="say('Month')"><label for=w2>30 days, large</label></div>
<p>Research notes about the search for lakes</p>
<select aria-label="Version" id=v1><option>3.15<option>3.11</select> <select aria-label="Version" id=v2><option>3.15<option>3.11</select>
<div class=tiles id=tiles></div>
<h2 id=deep>Lakes by depth</h2><table>{ROWS}</table><h2 id=end>Sources and notes</h2><p>The very end of it</p>
<browser-table></browser-table></div></main>
<script>history.scrollRestoration='manual';function say(t){{out.textContent=t}}
for(let i=0;i<12;i++){{const c=document.createElement('canvas');c.width=c.height=128;const g=c.getContext('2d');g.fillStyle=`hsl(${{i*30}} 60% 60%)`;g.fillRect(0,0,128,128);g.fillStyle='#000';g.fillText('t'+i,40,60);
 const m=new Image();m.src=c.toDataURL();m.style.left=(i%4)*128+'px';m.style.top=(i>>2)*128+'px';tiles.append(m)}}
customElements.define('find-box',class extends HTMLElement{{connectedCallback(){{const r=this.attachShadow({{mode:'open'}});r.innerHTML='<button>Search the site</button><dialog><input type=search aria-label="Search words"></dialog>';
 r.querySelector('button').onclick=()=>{{r.querySelector('dialog').show();r.querySelector('input').focus()}};r.querySelector('input').oninput=e=>say('Looking for '+e.target.value)}}}});
customElements.define('browser-table',class extends HTMLElement{{connectedCallback(){{const r=this.attachShadow({{mode:'open'}});r.innerHTML='<table><tr><th>Browser</th><th>First version</th></tr><tr><td>Safari</td><td>27.3</td></tr></table><slot></slot>'}}}});
function other(){{document.querySelector('#body').innerHTML='<h2>Another place</h2>'+[...Array(70)].map((_,i)=>`<p>Fresh line ${{i}}</p>`).join('')}}</script>"""
OUT = "out.textContent"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


def test_a_long_page_can_be_read_to_its_end(site):
    first, down, deep = use(site, LOOK, act({"do": "scroll", "name": "Sources and notes"}, {"do": "look"}),
                            act({"do": "scroll", "x": 400, "y": 300, "amount": -4000}, {"do": "look"}))
    assert 'row "13. | [Lake 13][4] | 887"' in first[1] and "Lake 390" not in first[1]
    assert "more things are further away" in first[1] and '"Sources and notes"' in first[1]
    assert not down[0] and "The very end of it" in down[1] and "Lake 390" in down[1]
    for later in (down, deep):                    # the page is not told all over again
        assert "Everything on the page" not in later[1] and "Topic 7" not in later[1]
    assert 'row "300. ' in deep[1] or 'row "280. ' in deep[1]


def test_nothing_is_sent_again_when_nothing_changed(site):
    _, a, b = use(site, LOOK, act({"do": "look"}), act({"do": "wait", "amount": 0.2}))
    assert len(a[1]) < 120 and len(b[1]) < 120 and "Nothing on the page has changed" in a[1]


@pytest.mark.parametrize("name, said", [("No, regular", "No picked"), ("30 days, large", "Month")])
def test_choices_that_the_site_draws_itself(site, name, said):
    first, done = use(site, LOOK, act(fill(name, "on"), {"do": "look"}))
    assert f'radio "{name}" not checked' in first[1]
    assert not done[0] and f'Now: radio "{name}" checked' in done[1] and page(site, OUT) == said


def test_inside_web_components(site):
    first, done = use(site, LOOK, act(fill("Search", "hyphens"), {"do": "look"}))
    assert 'button "Search the site"' in first[1]
    assert not done[0] and 'field "Search words" = "hyphens"' in done[1] and page(site, OUT) == "Looking for hyphens"
    end = use(site, LOOK, act({"do": "scroll", "name": "The very end of it"}, {"do": "look"}))[1]
    assert 'row "Safari | 27.3"' in end[1]


def test_the_same_name_with_nothing_to_tell_them_apart(site):
    _, asked, done = use(site, LOOK, act(fill("Version", "3.11")), act(fill("Version", "3.11", which=2)))
    assert "2 things are called" in asked[1] and '"which"' in asked[1] and "1 in view" in asked[1]
    assert not done[0] and page(site, "v1.value + ' ' + v2.value") == "3.15 3.11"


def test_a_map_of_many_pieces_is_one_drawing(site):
    first = use(site, LOOK)[0]
    assert "A drawing made of 8 pieces" in first[1]      # the lowest four are below the window
    assert first[1].count("A drawing") == 1 and len(first[2]) <= 1


def test_another_page_does_not_repeat_the_menus(site):
    results = use(site, LOOK, act(press("No, regular")))
    page(site, "other()")
    assert not results[1][0]
    first, turned = use_with(site, "other()")
    assert "This is another page now" in turned and "Fresh line 60" in turned
    assert "Topic 7" in first and "Topic 7" not in turned and "not listed again" in turned


def use_with(site, script):
    """A look, a change made by the page itself, and another look."""
    import asyncio

    from mcp import Client

    from changeview.web import build_web_server
    use(site, LOOK)

    async def go():
        async with Client(build_web_server(site["browser_port"])) as client:
            one = await client.call_tool("look_at_tab", {})
            page(site, script)
            two = await client.call_tool("look_at_tab", {})
        return ["\n".join(p.text for p in r.content if p.type == "text") for r in (one, two)]
    return asyncio.run(go())


def test_a_name_inside_another_word_is_not_a_match(site):
    done = use(site, LOOK, act(press("earch")))[1]
    assert "nothing on the page is called" in done[1]


def test_a_link_that_shows_only_when_reached(site):
    done = use(site, LOOK, act(press("Skip to search")))[1]
    assert not done[0] and page(site, OUT) == "Skipped"


def test_the_view_as_it_is_can_be_asked_for(site):
    _, now, missing = use(site, LOOK, ("open_picture", {"number": 0}), ("open_picture", {"number": 99}))
    assert not now[0] and len(now[2]) == 1 and missing[0] and "0 is the tab" in missing[1]


def test_keys_in_other_words(site):
    done = use(site, LOOK, act({"do": "key", "text": "page_down"}, {"do": "key", "text": "ArrowDown"}))[1]
    assert "Unknown key" not in done[1]


GRID = """document.querySelector('#body').innerHTML=`<h2><a href="#x">Which browsers</a></h2><h3><a href="/story">A story</a></h3>
<details><summary>Folded</summary><a href="#f">Inside the fold</a></details>
<table style="display:grid;grid-template-columns:repeat(3,200px)"><tbody style="display:contents"><tr style="display:contents"><th></th><th>Chrome</th><th>Safari</th></tr>
<tr style="display:contents"><th>some-feature</th><td></td><td><button>27.3</button></td><td style="display:none"></td></tr></tbody></table>`"""


def test_a_table_laid_out_as_a_grid_keeps_its_columns(site):
    _, seen = use_with(site, GRID)
    assert 'row " | Chrome | Safari"' in seen and 'row "some-feature |  | [27.3]"' in seen
    assert 'heading "Which browsers"\n' in seen and 'heading "A story" link' in seen
    assert 'clickable "Folded"' in seen and "Inside the fold" not in seen and "unnamed" not in seen


def test_two_links_to_the_same_place_are_one(site):
    _, seen = use_with(site, "document.querySelector('#body').innerHTML='<a href=\"#one\">Card</a> <a href=\"#one\">Card</a> <a href=\"#two\">Card two</a>'")
    port = site["browser_port"]
    with browser.TabLink(browser.find_tab("Web desk", port), port) as link:
        assert "problem" not in find(link, "Card")


def test_a_call_while_the_page_is_being_replaced_is_sent_again(monkeypatch):
    """GOV.UK, 28 December 2026: "Not attached to an active page" ended a whole call while the next page was coming."""
    link = browser.TabLink.__new__(browser.TabLink)
    link.count, answers, sent = 0, ["Not attached to an active page"] * 2 + [None], []
    monkeypatch.setattr(browser.time, "sleep", lambda s: None)
    link._send = lambda kind, data: sent.append(data)
    def reply():
        wrong = answers.pop(0)
        return {"id": link.count, **({"error": {"message": wrong}} if wrong else {"result": {"data": "x"}})}
    link._next = reply
    assert link.call("Page.captureScreenshot") == {"data": "x"} and len(sent) == 3
    answers[:] = ["Something else"]
    with pytest.raises(browser.BrowserProblem, match="Something else"):
        link.call("Page.captureScreenshot")


def test_reading_waits_for_a_page_that_is_just_coming():
    from changeview.page import read_page
    class Coming:
        tries, waited = 0, 0
        def _run(self, script):
            self.tries += 1
            if self.tries < 4:
                raise browser.BrowserProblem("The page did not let itself be read.")
            return {"items": [], "width": 100, "below": 0, "above": 0}
        def listen(self, seconds):
            self.waited += seconds
    link = Coming()
    assert read_page(link, 100, 1)["items"] == [] and link.waited == 0.75
