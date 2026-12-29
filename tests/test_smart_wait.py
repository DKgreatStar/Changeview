"""Waiting for what is needed, instead of for a number of seconds."""

import time

import pytest

pytest.importorskip("mcp")

from test_control import open_desk
from test_web import LOOK, act, press, use

SITE = """<!doctype html><title>Web desk</title><meta charset=utf-8><p id=out>Nothing done yet</p><button onclick="load()">Load</button><button onclick="slow()">Slow</button>
<label>Find <input id=box></label><button onclick="go()">Go</button><div id=list></div><script>function say(t){out.textContent=t}
let asked='',timer;box.oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{asked=box.value;say('Found '+asked)},350)};function go(){clearTimeout(timer);box.value=asked;say('Went for '+(asked||'nothing'))}
function load(){let n=0;const more=()=>{const b=document.createElement('button');b.textContent='Item '+ ++n;b.onclick=()=>say('Took '+b.textContent);list.append(b);if(n<8)setTimeout(more,300)};setTimeout(more,300)}
function slow(){list.innerHTML='<div role=progressbar>Loading</div>';setTimeout(()=>{list.innerHTML='<p>Report is ready</p><button onclick="say(\\'Opened\\')">Open report</button>'},3500)}</script>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


def test_a_look_waits_until_all_has_come(site):
    _, a = use(site, LOOK, act(press("Load"), {"do": "look"}))
    assert not a[0] and "Item 8" in a[1]


def test_a_name_that_is_still_loading(site):
    _, a = use(site, LOOK, act(press("Slow"), press("Open report")))
    assert "STOPPED" not in a[1] and "Opened" in a[1]


def test_waiting_for_words(site):
    _, a, b = use(site, LOOK, act(press("Slow"), {"do": "wait", "text": "report IS ready"}, press("Open report")),
                  act({"do": "wait", "text": "never there", "amount": 1}, press("Load")))
    assert "Opened" in a[1]
    assert "STOPPED at wait: 'never there' did not appear within 1 seconds" in b[1] and "1 steps after it" in b[1]


def test_a_name_that_does_not_exist_is_told_soon(site):
    began = time.monotonic()
    _, a = use(site, LOOK, act(press("No such thing")))
    assert "STOPPED" in a[1] and time.monotonic() - began < 12


def test_a_search_that_runs_while_one_types(site):
    from test_web import fill
    _, a = use(site, LOOK, act(fill("Find", "quantum"), press("Go")))
    assert "Went for quantum" in a[1]
