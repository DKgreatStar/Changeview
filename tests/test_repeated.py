"""A new list or page repeats words of the one before. They are told where they stand, so that no entry seems to lack them."""

import http.server
import re
import threading

import pytest

pytest.importorskip("mcp")

from changeview import browser

from test_control import open_desk
from test_web import LOOK, act, press, use

HEAD = "<!doctype html><title>Web desk</title><meta charset=utf-8><body style='font:18px Arial;margin:20px'>"
QUOTES = [[("Sunny days", "humor love"), ("Rainy days", "life"), ("Windy days", "humor books"), ("Long days", "love truth"), ("Late days", "hope")],
          [("Open doors", "humor love women"), ("Shut doors", "books romantic"), ("Red doors", "life old"), ("Old doors", "truth new"), ("My doors", "hope love")]]


MENU = "".join(f"<p>Menu line {n}</p>" for n in range(30))


def quotes(n: int, top: str = "") -> str:
    said = "".join(f"<div><span>{q}</span> <span>by</span> <b>{q.split()[0]} Writer</b><p>" + " ".join(f"<a href='#{w}'>{w}</a>" for w in t.split()) + "</p></div>"
                   for q, t in QUOTES[n - 1])
    return HEAD + f"<h1>Said</h1>{top}{said}<a href='/quotes/{n + 1}'>Next</a>"


TOTALS = HEAD + """<h1>Totals</h1><table id=t></table><button onclick="show(1)">Next</button><script>const show = k => t.innerHTML =
[['Oars', 2 + k], ['Venue', 7], ['Travel', 3 + k], ['Tea', 5 + k], ['Rent', 9], ['Fuel', 9], ['Boats', 9], ['Keys', 9], ['Post', 1 + k], ['Admin', 4 + k], ['All', 60 + k]]
.map(r => `<tr><td>${r[0]}</td><td>£${r[1]}.00</td></tr>`).join(''); show(0);</script>"""


@pytest.fixture(scope="module")
def birds():
    class Pages(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            kind, _, number = self.path.strip("/").partition("/")
            body = (quotes(int(number), MENU if kind == "quotesmenu" else "") if kind.startswith("quotes") else TOTALS).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", []
    server.shutdown()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    yield from open_desk(tmp_path_factory, HEAD, "Web desk")


def go(site, address: str, then: str = "void 0") -> None:
    port = site["browser_port"]
    with browser.TabLink(browser.find_tab("Web desk", port), port) as link:
        link.call("Page.navigate", url=address)
        for _ in range(40):
            link.listen(0.1)
            if link._run(f"location.href === {address!r} && document.readyState === 'complete'"):
                break
        link._run(then)


@pytest.mark.parametrize("kind", ["quotes", "quotesmenu"])
def test_a_new_entry_keeps_the_words_the_last_page_had_too(site, birds, kind):
    """The tags "humor" and "love" were on the page before. Left out, the new quote would seem to have one tag only."""
    go(site, f"{birds[0]}/{kind}/1")
    _, a = use(site, LOOK, act(press("Next")))
    def entry(first, then):
        return a[1][a[1].index(first):a[1].index(then)]
    assert all(re.search(rf"\b{w}\b", entry("Open doors", "Shut doors")) for w in ("humor", "love", "women"))
    assert all(re.search(rf"\b{w}\b", entry("Shut doors", "Red doors")) for w in ("books", "romantic"))
    assert all(re.search(rf"\b{w}\b", a[1][a[1].index("My doors"):]) for w in ("hope", "love"))


def test_a_table_says_which_rows_stayed(site, birds):
    """Left out without a word, the row "Venue" would seem to be missing from the new table."""
    go(site, f"{birds[0]}/totals")
    _, a = use(site, LOOK, act(press("Next")))
    said = a[1]
    assert said.index("Oars | £3.00") < said.index('"Venue | £7.00"') < said.index("Travel | £4.00")
    assert said.index("Tea | £6.00") < said.index("(4 rows here as before)") < said.index("Post | £2.00") and "Rent" not in said
