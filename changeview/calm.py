"""Knowing that a page is done, in place of waiting to see whether something still comes.

While steps are being taken, the page keeps a list of the short timers it has set. Together with the requests
the browser reports, running transitions and changes to the page that says whether anything is still on its way.
Where that is not certain, such as with frames or live connections, `sure` is False and the usual pause is kept.
"""

from __future__ import annotations

import contextlib
import os
import time

from .browser import BrowserProblem, LinkLost, NoAnswer

LOADS = {"Document", "Script", "Stylesheet", "XHR", "Fetch", "Image", "Font"}
SHORT_TIMER = 1500          # milliseconds. Longer timers, such as those that take a message away again, are not waited for
LONGEST_ANSWER = 3.0        # seconds a request is waited for
LIVE = 2.0                  # seconds in which an answer over a live connection can still come

WATCH = r"""(() => { const K = Symbol.for('changeview calm'), w = window; if (w[K]) return; const now = () => performance.now(), old = {}, mine = {}, live = new Map(), ticking = new Map(), gone = new Set(); let depth = 0;
  const st = w[K] = {live, ticking, changes: 0, until: 0};
  // Each one is on the list until it has run once. What sets itself again and again is a clock or a game, not something still to come.
  // But as long as such a timer changes the page, nobody can say that it is done, so it is on a list of its own
  const seen = () => { const n = look.takeRecords().length; st.changes += n; return n; };
  const look = new MutationObserver(all => { st.changes += all.length; });
  const watch = (name, stop, due) => { if (!w[name]) return; const set = old[name] = w[name], clear = old[stop] = w[stop]; st[name] = set.bind(w);
    w[name] = mine[name] = {[name](f, d, ...rest) { const wait = due(d); if (typeof f !== 'function') { st.until = Math.max(st.until, now() + Math.min(wait, SHORT) + 50); return set.apply(w, arguments); }
      const level = depth + 1; let key; const id = set.call(w, function (...a) { live.delete(key); const was = depth; depth = level; if (name === 'setInterval') seen(); try { return f.apply(this, a); } finally { depth = was; if (name === 'setInterval' && !gone.has(key) && seen()) ticking.set(key, now() + 2 * wait + 200); } }, d, ...rest);
      key = stop + id; if (wait <= SHORT) live.set(key, [now() + wait, level]); return id; }}[name];
    w[stop] = mine[stop] = {[stop](id) { gone.add('clearInterval' + id); ticking.delete('clearInterval' + id); live.delete(stop + id); live.delete((stop === 'clearTimeout' ? 'clearInterval' : 'clearTimeout') + id); return clear.call(w, id); }}[stop]; };
  watch('setTimeout', 'clearTimeout', d => +d || 0); watch('setInterval', 'clearInterval', d => +d || 0);
  watch('requestAnimationFrame', 'cancelAnimationFrame', () => 20); watch('requestIdleCallback', 'cancelIdleCallback', d => +d?.timeout || 50); let post = null;
  if (w.Worker) { post = w.Worker.prototype.postMessage; w.Worker.prototype.postMessage = function (...a) { st.until = now() + 1000; return post.apply(this, a); }; }
  look.observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
  st.off = () => { look.disconnect(); for (const n in mine) if (w[n] === mine[n]) w[n] = old[n]; if (post) w.Worker.prototype.postMessage = post; delete w[K]; }; })()""".replace("SHORT", str(SHORT_TIMER))
UNWATCH = "window[Symbol.for('changeview calm')]?.off()"
# Two drawn frames in which nothing happens and nothing is waited for: "done". "waits": something that comes once is still to come
DONE = r"""(async () => { const st = window[Symbol.for('changeview calm')]; if (!st || [...document.querySelectorAll('iframe,frame')].some(f => { const r = f.getBoundingClientRect(); return r.width > 40 && r.height > 40; })) return '';
  const was = st.changes, y = scrollY, at = location.href; await new Promise(r => { st.requestAnimationFrame(() => st.requestAnimationFrame(r)); st.setTimeout(r, 150); });
  const now = performance.now(), timers = [...st.live.values()].filter(([due]) => due + 1500 > now);
  if (st.until > now || [...st.ticking.values()].some(until => until > now) || timers.some(([, level]) => level < AGAIN)) return 'waits'; if (timers.length) return '';
  const moves = document.getAnimations().some(a => a.playState === 'running' && isFinite(a.effect?.getComputedTiming().endTime ?? Infinity));
  return st.changes === was && scrollY === y && location.href === at && !moves && document.readyState === 'complete' ? 'done' : ''; })()""".replace("AGAIN", "70")


class Signs:
    """What the browser says about requests, and the script that watches the page."""

    def __init__(self, link) -> None:
        self.link, self.open, self.live, self.waits = link, {}, 0.0, False
        link.signs = self
        link.call("Network.enable")
        self.script = link.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH).get("identifier")
        link._run(WATCH)

    def heard(self, method: str, given: dict) -> None:
        number = given.get("requestId")
        if method == "Network.requestWillBeSent" and given.get("type") in LOADS:
            self.open[number] = time.monotonic()
        elif method in ("Network.loadingFinished", "Network.loadingFailed"):
            self.open.pop(number, None)
        elif method in ("Network.webSocketFrameSent", "Network.webSocketCreated", "Network.eventSourceMessageReceived"):
            self.live = time.monotonic() + LIVE

    def sure(self) -> bool:
        """True only when nothing more is coming, as far as can be known."""
        try:
            done = self.link._run(DONE)
        except (LinkLost, NoAnswer):
            raise
        except BrowserProblem:                 # one page is just being replaced by the next
            return False
        self.waits = done == "waits" or any(time.monotonic() - t < LONGEST_ANSWER for t in self.open.values())
        return done == "done" and not self.open and time.monotonic() > self.live

    def end(self) -> None:
        self.link.signs = None
        with contextlib.suppress(BrowserProblem):
            self.link._run(UNWATCH)
            self.link.call("Page.removeScriptToEvaluateOnNewDocument", identifier=self.script)


@contextlib.contextmanager
def watched(link):
    """While steps are taken. The page is left as it was."""
    if os.environ.get("CHANGEVIEW_OLD_WAITS"):      # for comparing
        yield None
        return
    signs = Signs(link)
    try:
        yield signs
    finally:
        signs.end()


def sure(link) -> bool:
    """Whether the page is certainly done. False when nobody watches it."""
    signs = getattr(link, "signs", None)
    return bool(signs) and signs.sure() and signs.sure()


def waits(link) -> bool:
    """Whether something that comes once is known to be on its way, as of the last `sure`."""
    signs = getattr(link, "signs", None)
    return bool(signs) and signs.waits
