"""Only the parts of a page that a question is about, and going through the pages of a list."""

import asyncio

import pytest

pytest.importorskip("mcp")
from mcp import Client

from changeview.fitting import SMALL, fit, fits, passage, words_of
from changeview.web import build_web_server
from test_control import open_desk

FILLER = "\n".join(f'heading "Entry {n}"\n"About thing number {n}, which nobody asked for"' for n in range(40))
PAGE = """<!doctype html><title>Long list</title><h1>Papers</h1>
<label>Search <input id=q></label><button>Search papers</button><a href="#a">About us</a>
<div id=list></div><button id=next>Next page</button><p id=foot>The archive opened in 1969.</p>
<script>
let page = 0; const list = document.getElementById('list');
const show = () => { list.innerHTML = Array.from({length: 15}, (_, i) => page * 15 + i + 1).map(n => `<h2>Paper ${n}: ${n === 52 ? 'Principles for a Quantum Network' : 'Notes on subject ' + n}</h2><p>By writer ${n}, who has written about this at some length elsewhere. ${n === 52 ? 'March 2023' : 'May 1999'}</p>`).join(''); };
show(); document.getElementById('next').onclick = () => { if (page < 4) { page++; setTimeout(show, 300); } };
</script>"""


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    yield from open_desk(tmp_path_factory, PAGE, "Long list")


def ask(desk, *calls):
    async def go():
        async with Client(build_web_server(desk["browser_port"])) as client:
            return ["\n".join(p.text for p in (await client.call_tool(name, given)).content if p.type == "text") for name, given in calls]
    return asyncio.run(go())


def test_words_fit_whichever_way_they_are_written():
    assert fits('heading "Principles for a Quantum Internet"', words_of(["quantum internet"]))
    assert fits('"Café in Zürich"', words_of(["zurich"]))
    assert not fits('row "120 | 7"', words_of(["12"]))
    assert not fits('"research"', words_of(["search"]))


def test_only_the_part_with_the_words_is_sent():
    text = f'Everything on the page:\nfield "City" = empty\n{FILLER}\nheading "Harbour"\n"Opened in 1912"\nheading "Later"\nlink "Next page"'
    told = fit(text, ["opened"])
    assert 'heading "Harbour"\n"Opened in 1912"' in told and "thing number" not in told
    assert 'field "City"' in told and 'link "Next page"' in told and "other lines are not shown" in told
    assert len(told) < len(text) / 5


def test_a_row_brings_the_names_of_its_columns():
    rows = "\n".join(f'row "Town {n} | {n * 7}"' for n in range(80))
    told = fit(f'Everything on the page:\nrow "Name | People"\n{rows}', ["Town 33"])
    assert 'row "Name | People"' in told and 'row "Town 33 | 231"' in told and "Town 34" not in told


def test_nothing_is_held_back_when_the_words_are_missing_or_the_text_is_short():
    text = "Everything on the page:\n" + FILLER
    told = fit(text, ["zebra"])
    assert told.endswith(text) and "None of the words" in told
    short = "Everything on the page:\n" + '"a"\n' * 20
    assert len(short) < SMALL and fit(short, ["a"]) == short


def test_a_look_with_words_reaches_the_whole_page(desk):
    all_, some = ask(desk, ("look_at_tab", {}), ("look_at_tab", {"find": ["archive opened"]}))
    assert "1969" in all_ and "1969" in some and "writer 3" in all_ and "writer 3" not in some
    assert 'button "Next page"' in some


def test_it_goes_on_through_the_pages_until_the_words_are_there(desk):
    _, told, end, nowhere = ask(desk, ("look_at_tab", {}),
                                ("act_in_tab", {"steps": [{"do": "find", "text": "quantum network", "name": "Next page"}]}),
                                ("act_in_tab", {"steps": [{"do": "find", "text": "zebra", "name": "Next page"}, {"do": "click", "name": "About us"}]}),
                                ("act_in_tab", {"steps": [{"do": "find", "text": "zebra", "name": "Older"}]}))
    assert "after 3 times 'Next page'" in told and "March 2023" in told and "Paper 50" not in told
    assert "was not on any page" in end and "About us" not in end.split("\n")[0]
    assert "could not go on" in nowhere


def test_what_was_found_is_shown_with_what_stands_around_it():
    names = ["Python 3.7.4", "July 8, 2019", "Download", "Python 3.5.7", "March 18, 2019", "Download", "Release notes", "Python 3.4.10"]
    assert passage(names, words_of(["python 3.5.7"])) == "July 8, 2019 | Download | Python 3.5.7 | March 18, 2019 | Download | Release notes | Python 3.4.10"
    long = "word " * 100 + "needle here " + "word " * 100
    assert "needle here" in passage([long], words_of(["needle"])) and len(passage([long], words_of(["needle"]))) < 200
    assert "2 more places" in passage(["cat", *"abcdefgh", "cat", *"abcdefgh", "cat", *"abcdefgh", "cat"], words_of(["cat"]))
    text = "Everything on the page:\n" + FILLER + '\nlink "Next page"'
    after = fit(text, ["Paper 7"], told=True)
    assert "None of the words" not in after and 'link "Next page"' in after and len(after) < 400


def test_words_that_were_on_the_page_all_along_are_shown_too(desk):
    """The page does not change when words are found on it. "Nothing on the page has changed" alone left out what was asked for."""
    _, told = ask(desk, ("look_at_tab", {}), ("act_in_tab", {"steps": [{"do": "find", "text": "archive opened"}]}))
    assert "The archive opened in 1969." in told, told
