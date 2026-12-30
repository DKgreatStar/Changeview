"""Going on as soon as the page is done, without missing what still comes, and leaving the page as it was."""

import time

import pytest

pytest.importorskip("mcp")

from changeview import browser, calm
from test_control import open_desk
from test_web import LOOK, act, press, use

SITE = """<!doctype html><title>Web desk</title><meta charset=utf-8><button onclick="setTimeout(()=>say('Timer came'),900)">Timer</button>
<button onclick="chain()">Chain</button><button onclick="frames(0)">Frames</button><button onclick="every()">Interval</button><button onclick="work()">Worker</button><button onclick="count()">Counter</button><button onclick="0">Nothing</button>
<div id=list></div><p id=clock></p><script>const say=t=>{const p=document.createElement('p');p.textContent=t;list.append(p)};const first=[setTimeout,clearTimeout,setInterval,requestAnimationFrame,Worker.prototype.postMessage];
window.untouched=()=>[setTimeout,clearTimeout,setInterval,requestAnimationFrame,Worker.prototype.postMessage].every((f,i)=>f===first[i]);
let n=0;const chain=()=>++n<6?setTimeout(chain,150):say('Chain came'),frames=k=>k<40?requestAnimationFrame(()=>frames(k+1)):say('Frames came');
const count=()=>{let k=0;const i=setInterval(()=>{clock.textContent='step '+ ++k;if(k>11){clearInterval(i);say('Counter came')}},150)};
const every=()=>{const i=setInterval(()=>{clearInterval(i);say('Interval came')},600)};
const work=()=>{const w=new Worker(URL.createObjectURL(new Blob(["onmessage=()=>{const t=Date.now();while(Date.now()-t<500);postMessage(1)}"])));w.onmessage=()=>say('Worker came');w.postMessage(1)};
</script>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


@pytest.mark.parametrize("name", ["Timer", "Chain", "Frames", "Interval", "Worker", "Counter"])
def test_what_comes_late_is_still_seen(site, name):
    _, a = use(site, LOOK, act(press(name)))
    assert not a[0] and f"{name} came" in a[1]


def link_to(site):
    port = site["browser_port"]
    tab, = [t for t in browser.list_tabs(port) if t.title == "Web desk"]
    return browser.TabLink(tab, port)


def test_the_page_is_left_as_it_was(site):
    use(site, LOOK, act(press("Timer")))
    with link_to(site) as link:
        assert link._run("untouched()") is True
        with calm.watched(link):
            assert link._run("untouched()") is False
        assert link._run("untouched()") is True


def test_sure_only_when_nothing_is_coming(site):
    with link_to(site) as link, calm.watched(link):
        link.listen(1.2)
        assert calm.sure(link)
        link._run("void setTimeout(() => 0, 1200)")
        assert not calm.sure(link) and calm.waits(link)
        link.listen(1.4)
        assert calm.sure(link) and not calm.waits(link)
        link._run("window.tick = setInterval(() => { clock.textContent = Date.now() }, 100)")
        link.listen(0.3)
        assert not any(calm.sure(link) for _ in range(8))   # a clock: not certain, so the usual pause is kept
        link._run("clearInterval(window.tick)")


def test_nobody_watching_means_not_sure(site):
    with link_to(site) as link:
        assert not calm.sure(link) and not calm.waits(link)


def test_old_waits_can_be_had_back(site, monkeypatch):
    monkeypatch.setenv("CHANGEVIEW_OLD_WAITS", "1")
    with link_to(site) as link, calm.watched(link) as signs:
        assert signs is None and link._run("untouched()") is True
