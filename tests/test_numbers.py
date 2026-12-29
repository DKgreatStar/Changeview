"""Using things by a number that stays theirs."""

import re

import pytest

pytest.importorskip("mcp")

from test_control import open_desk
from test_web import LOOK, act, press, use

SITE = """<!doctype html><title>Web desk</title><meta charset=utf-8><p id=out>Nothing done yet</p>
<p>Anna <button onclick="say('Anna open')">Open</button></p><p>Ben <button onclick="say('Ben open');this.parentElement.nextElementSibling.remove()">Open</button></p><p>Cleo <button onclick="say('Cleo open')">Open</button></p>
<p>Dora <button onclick="say('Dora open')">Open</button></p><table><tr><td>Order 7</td><td><button onclick="say('Seven taken')">Take</button></td></tr><tr><td>Order 8</td><td><button onclick="say('Eight taken')">Take</button></td></tr></table><label>City <input id=city></label><button onclick="say('City '+city.value)">Only one</button>
<button onclick="say('Icon')"><svg width=20 height=20><rect width=20 height=20 /></svg></button><script>function say(t){out.textContent=t}</script>"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, SITE, "Web desk")


@pytest.fixture(autouse=True)
def all_numbers(monkeypatch):
    monkeypatch.setenv("CHANGEVIEW_NUMBERS", "all")


def numbers(text):
    return [int(n) for n in re.findall(r'"Open" #(\d+)', text)]


def test_the_right_one_of_several(site):
    first, a = use(site, LOOK, act({"do": "click", "n": 2}, {"do": "look"}, {"do": "click", "n": 4}))
    assert numbers(first[1]) == [1, 2, 3, 4]
    assert "Ben open" in a[1] and "Dora open" in a[1]            # Cleo is gone, and Dora still is number 4


def test_a_button_in_a_table(site):
    n = int(re.search(r'row "Order 8 \| \[Take #(\d+)\]"', use(site, LOOK)[0][1])[1])
    _, a = use(site, LOOK, act({"do": "click", "n": n}))
    assert "Eight taken" in a[1]


def test_what_is_gone_is_said(site):
    _, a = use(site, LOOK, act({"do": "click", "n": 2}, {"do": "click", "n": 3}))
    assert "STOPPED at click #3: #3 is no longer on the page" in a[1]


def test_filling_in_by_number_and_names_still_work(site):
    first = use(site, LOOK)[0][1]
    n = int(re.search(r'field "City" #(\d+)', first)[1])
    _, a = use(site, LOOK, act({"do": "set", "n": n, "text": "Oslo"}, press("Only one")))
    assert "City Oslo" in a[1]


def test_only_what_needs_one(site, monkeypatch):
    monkeypatch.delenv("CHANGEVIEW_NUMBERS")
    first = use(site, LOOK)[0][1]
    assert len(numbers(first)) == 4 and '"Only one" #' not in first and re.search(r'"unnamed \d+" #', first)
