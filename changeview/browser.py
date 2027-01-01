"""Look at one browser tab directly, through the debugging port that Chrome, Edge and other
Chromium browsers offer to automation tools.

It only ever connects to this computer, only sees ordinary web pages, and only runs the fixed
scripts below. Nothing here may print, because the MCP server uses it.
"""

from __future__ import annotations

import base64
import hashlib
import html
import http.client
import json
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np

from .config import private_folder

HOST = "127.0.0.1"
PORT = 9222
START_SECONDS = 20
MAX_MESSAGE = 100_000_000
MOST_WORDS, MOST_BOXES = 1000, 5         # letters in one text from a page, and pop-up boxes told of in one answer
UNSEEN = re.compile("(?:[^\\S ]|[\\x00-\\x1f\\x7f-\\x9f\\u061c\\u180e\\u200b-\\u200f\\u2028-\\u202e\\u2060-\\u2069\\ufeff\\U000e0000-\\U000e007f])+")      # line breaks, and signs that show nothing or turn text around. Ordinary spaces stay: two of them mark an empty cell
NEWS = {"Runtime.exceptionThrown", "Runtime.consoleAPICalled", "Log.entryAdded"}

# Moves the page's main video to a time and returns that frame. Adverts are left alone, and
# protected video is refused.
VIDEO_LOOK = """(async (time, width, height, settled) => {
  const wait = ms => new Promise(done => setTimeout(done, ms));
  // By the clock, because browsers slow down the timers of hidden tabs
  const until = async ready => { for (const end = Date.now() + 10000; !ready() && Date.now() < end;) await wait(200); };
  const size = v => v.clientWidth * v.clientHeight;
  const v = [...document.querySelectorAll('video')].filter(size).sort((a, b) => size(b) - size(a))[0];
  const advert = () => document.querySelector('.ad-showing');
  if (!v) return {problem: 'none'};
  if (advert()) return {problem: 'advert'};
  if (v.mediaKeys) return {problem: 'protected'};
  await until(() => v.readyState >= 1 || advert());
  if (advert()) return {problem: 'advert'};
  if (v.readyState < 1) return {problem: 'late'};
  if (time > v.duration) return {problem: 'end', duration: v.duration};
  v.pause();
  if (Math.abs(v.currentTime - time) > 0.01) {
    await new Promise(done => {
      v.addEventListener('seeked', done, {once: true});
      v.currentTime = time;
      setTimeout(done, 10000);
    });
  }
  const loaded = () => !v.seeking && v.readyState >= 2 && v.videoWidth > 0;
  await until(loaded);
  if (advert()) return {problem: 'advert'};
  if (!loaded()) return {problem: 'late'};
  // It can start loading again in another quality. In a sharp video that has settled there is little to wait for
  await wait(settled && v.videoWidth >= 1280 ? 30 : 250);
  if (!loaded()) return {problem: 'late'};
  const canvas = document.createElement('canvas');
  canvas.width = width || Math.max(1280, Math.min(1920, v.videoWidth));
  canvas.height = height || Math.round(canvas.width * v.videoHeight / v.videoWidth);
  canvas.getContext('2d').drawImage(v, 0, 0, canvas.width, canvas.height);
  try {
    return {data: canvas.toDataURL('image/jpeg', 0.92).split(',')[1], sharp: v.videoWidth};
  } catch (blocked) {
    return {problem: 'locked'};
  }
})"""

VIDEO_STATE = """(() => {
  const size = v => v.clientWidth * v.clientHeight;
  const v = [...document.querySelectorAll('video')].filter(size).sort((a, b) => size(b) - size(a))[0];
  return v ? {at: v.currentTime, paused: v.paused, duration: isFinite(v.duration) ? v.duration : 0,
              advert: !!document.querySelector('.ad-showing')} : null;
})()"""

# Opens the site's own list of what is said. YouTube only shows it after "...more" and then "Show transcript"
SHOW_TRANSCRIPT = """(() => {
  if (!/(^|\\.)youtube\\.com$/.test(location.hostname)) return false;
  if (document.querySelector('ytd-transcript-segment-renderer, transcript-segment-view-model')) return true;
  const more = document.querySelector('ytd-watch-metadata #description #expand, ytd-watch-metadata tp-yt-paper-button#expand');
  if (more && more.checkVisibility()) more.click();
  const button = document.querySelector('ytd-video-description-transcript-section-renderer button');
  if (!button) return null;                    // the page is still loading, or this video has none
  button.click();
  return true;
})()"""

# The rows of that list as they are shown. A short video has only a few, and only here are they surely speech
TRANSCRIPT_LINES = """[...document.querySelectorAll('ytd-transcript-segment-renderer, transcript-segment-view-model')]
  .filter(row => row.checkVisibility()).map(row => row.innerText).join('\\n')"""

# Where the site's own Skip button is, once it can be pressed
# A look pauses the video, and that can hit an advert that is just starting. It would then never end
ADVERT_GO = """(() => {
  const v = document.querySelector('.ad-showing video');
  if (!v || !v.paused) return false;
  v.play().catch(() => 0);
  return true;
})()"""

ADVERT_SKIP = """(() => {
  if (!/(^|\\.)youtube\\.com$/.test(location.hostname) || !document.querySelector('.ad-showing')) return null;     // another site could dress up any button as this one
  for (const b of document.querySelectorAll('.ytp-skip-ad-button, .ytp-ad-skip-button-modern, .ytp-ad-skip-button')) {
    const r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    if (b.disabled || r.width < 8 || r.height < 8 || !b.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    const top = document.elementFromPoint(x, y);
    if (top && (b === top || b.contains(top))) return {x, y};
  }
  return null;
})()"""

VIDEO_RESTORE = """((at, paused) => {
  const size = v => v.clientWidth * v.clientHeight;
  const v = [...document.querySelectorAll('video')].filter(size).sort((a, b) => size(b) - size(a))[0];
  if (!v || document.querySelector('.ad-showing')) return;
  v.currentTime = at;
  if (!paused) v.play().catch(() => {});
})"""


RECONNECTS = 20              # tries, half a second apart. Counting seconds would count the sleep as well


class BrowserProblem(RuntimeError):
    """Something the person or the AI can act on."""


class NoAnswer(BrowserProblem):
    """The tab took too long."""


class LinkLost(BrowserProblem):
    """The connection ended: the tab was closed, or the computer slept."""


class AdvertPlaying(BrowserProblem):
    pass


class VideoNotReady(BrowserProblem):
    """That moment did not load. Trying again often helps."""


class VideoLocked(BrowserProblem):
    """The site does not let a page script read its video, so only the tab itself can be pictured."""


@dataclass
class Tab:
    id: str
    title: str
    address: str        # without the part after ?, which can hold private details
    page: str = field(default="", repr=False)      # tells two videos at one address apart, without saying what is after the ?

    @property
    def short(self) -> str:
        return self.id[:8]


def list_tabs(port: int = PORT) -> list[Tab]:
    """Ordinary web pages that are open, the most recently used first."""
    try:
        link = http.client.HTTPConnection(HOST, port, timeout=5)
        try:
            link.request("GET", "/json/list")
            found = json.loads(link.getresponse().read(MAX_MESSAGE))
        finally:
            link.close()
        tabs = []
        for item in found:
            parts = urlsplit(str(item.get("url", "")))
            # Settings pages, extensions and local files are not ordinary web pages
            if item.get("type") != "page" or parts.scheme not in ("http", "https") \
                    or not re.fullmatch(r"[A-Za-z0-9-]+", str(item.get("id", ""))):
                continue
            title = " ".join(html.unescape(str(item.get("title", ""))).split())[:120]
            tabs.append(Tab(item["id"], title, f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"[:200], page_of(parts)))
        return tabs
    except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException) as problem:
        raise BrowserProblem(
            f"No browser is ready to connect on port {port}. The person can open one with "
            "`python -m changeview browser`, or start their automation browser with "
            f"--remote-debugging-port={port}.") from problem


def page_of(parts) -> str:
    """A code for the page: the same for a video opened at another second or from a playlist, another one for the next video."""
    asked = parse_qs(parts.query)
    which = f"v={asked['v'][0]}" if "v" in asked and (parts.hostname or "").endswith("youtube.com") else parts.query
    return hashlib.sha256(f"{parts.netloc}{parts.path}?{which}".encode("utf-8", "replace")).hexdigest()


def still_there(tab: Tab, port: int = PORT) -> bool:
    """Whether the tab still shows the page it was found with, and not the next video."""
    try:
        now = next((t for t in list_tabs(port) if t.id == tab.id), None)
    except BrowserProblem:
        return True                            # no answer says nothing about the page
    # Other sites may note the time of the video behind the ?, so there only the address counts
    youtube = (urlsplit(tab.address).hostname or "").endswith("youtube.com")
    return now is None or now.address == tab.address and (not youtube or now.page == tab.page)


def find_tab(wanted: str = "", port: int = PORT) -> Tab:
    """One tab, by the id from list_tabs or by words from its title or address."""
    tabs = list_tabs(port)
    if not tabs:
        raise BrowserProblem("The browser has no web page open.")
    words = wanted.strip().lower()
    if not words:
        if len(tabs) == 1:
            return tabs[0]
        matches = tabs
    else:
        matches = [t for t in tabs if len(words) >= 8 and t.id.lower().startswith(words)] or \
            [t for t in tabs if words in t.title.lower() or words in t.address.lower()]
    if len(matches) == 1:
        return matches[0]
    raise BrowserProblem(("More than one tab fits. " if matches else "No tab fits that. ") +
                         "Say which one by its id:\n" + describe_tabs(matches or tabs))


def describe_tabs(tabs: list[Tab]) -> str:
    return "\n".join(f"{t.short}  {t.title or '(no title)'}  {t.address}" for t in tabs)


class TabLink:
    """A connection to one tab. Speaks just enough of the WebSocket standard for this job."""

    def __init__(self, tab: Tab, port: int = PORT):
        self.tab, self.port, self.buffer, self.count = tab, port, b"", 0
        self.news: list[dict] = []         # errors the page reports, once someone asks for them
        self.boxes: str | None = None      # how to answer the page's pop-up boxes. None: leave them alone
        self.box_notes: list[str] = []
        self.stream: list[tuple[float, str]] | None = None     # a picture for every change, when wanted
        self.watch = None                      # told of every event, by the checking mode
        self.signs = None                      # knows whether the page is done, while steps are taken: see calm.py
        self.exact = False                     # time the stream's pictures by when they were drawn
        self.home = ""                         # the website the AI last saw here. Steps stop when the tab leaves it
        self.deadline = time.monotonic() + 10
        try:
            self.socket = socket.create_connection((HOST, port), timeout=10)
        except OSError as problem:
            raise BrowserProblem("The browser was closed.") from problem
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.socket.sendall((f"GET /devtools/page/{tab.id} HTTP/1.1\r\nHost: {HOST}:{port}\r\n"
                                 "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                                 f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            while b"\r\n\r\n" not in self.buffer:
                self._more()
                if len(self.buffer) > 65536:
                    raise BrowserProblem("The browser gave an unexpected answer.")
            head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
            proof = base64.b64encode(hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            if b" 101 " not in head.split(b"\r\n")[0] + b" " or proof not in head:
                raise BrowserProblem("That tab was closed, or the browser refused the connection.")
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> "TabLink":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        self.socket.close()

    def reconnect(self) -> None:
        """Connect to the same tab again, for example after the computer slept."""
        self.close()
        for left in reversed(range(RECONNECTS)):
            try:
                self.__init__(self.tab, self.port)
                self.wake()
                return
            except BrowserProblem as problem:
                if not left:
                    raise LinkLost("The tab was closed.") from problem
                time.sleep(0.5)

    # ---- messages --------------------------------------------------------
    def _more(self) -> None:
        left = self.deadline - time.monotonic()
        try:
            if left <= 0:
                raise TimeoutError
            self.socket.settimeout(left)
            data = self.socket.recv(1 << 20)
        except TimeoutError as problem:
            if time.monotonic() > self.deadline + 30:      # far too late: the computer slept meanwhile
                raise LinkLost("The connection to the tab was lost.") from problem
            raise NoAnswer("The tab did not answer in time. It may be hidden or minimized, so bring "
                                 "it to the front and try again.") from problem
        except OSError as problem:
            raise LinkLost("The connection to the tab was lost.") from problem
        if not data:
            raise LinkLost("The tab was closed.")
        self.buffer += data

    def _take(self, size: int) -> bytes:
        if size > MAX_MESSAGE:
            raise BrowserProblem("The browser sent too much at once.")
        if len(self.buffer) < size:
            pieces, have = [self.buffer], len(self.buffer)
            while have < size:                 # joining once keeps large pictures fast
                self.buffer = b""
                self._more()
                pieces.append(self.buffer)
                have += len(self.buffer)
            self.buffer = b"".join(pieces)
        taken, self.buffer = self.buffer[:size], self.buffer[size:]
        return taken

    def _send(self, kind: int, data: bytes) -> None:
        size = len(data)
        head = bytes([0x80 | kind])
        if size < 126:
            head += bytes([0x80 | size])
        elif size < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", size)
        mask = os.urandom(4)
        hidden = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        try:
            self.socket.sendall(head + mask + hidden)
        except OSError as problem:
            raise LinkLost("The connection to the tab was lost.") from problem

    def _receive(self) -> bytes:
        whole = b""
        while True:
            first, second = self._take(2)
            size = second & 0x7F
            if size == 126:
                size, = struct.unpack(">H", self._take(2))
            elif size == 127:
                size, = struct.unpack(">Q", self._take(8))
            mask = self._take(4) if second & 0x80 else b""
            data = self._take(size)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            kind = first & 0x0F
            if kind == 8:
                raise LinkLost("The tab was closed.")
            if kind == 9:
                self._send(10, data)
            if kind in (0, 1, 2):
                whole += data
                if len(whole) > MAX_MESSAGE:
                    raise BrowserProblem("The browser sent too much at once.")
                if first & 0x80:
                    return whole

    def call(self, method: str, seconds: float = 15, **given) -> dict:
        until = time.monotonic() + min(5, seconds)
        while True:                            # between two pages there is a moment without any: nothing was done, so ask again
            try:
                return self._call(method, seconds, given)
            except BrowserProblem as problem:
                if "Not attached to an active page" not in str(problem) or time.monotonic() > until:
                    raise
                time.sleep(0.15)

    def _call(self, method: str, seconds: float, given: dict) -> dict:
        self.count += 1
        wanted = self.count
        self.deadline = time.monotonic() + seconds
        self._send(1, json.dumps({"id": wanted, "method": method, "params": given}).encode())
        while True:
            reply = self._next()
            if reply.get("id") == wanted:
                if "error" in reply:
                    raise BrowserProblem(f"The browser could not do that: {reply['error'].get('message')}")
                return reply.get("result", {})

    def listen(self, seconds: float) -> None:
        """Take in what the page sends by itself for a while."""
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0:
            if self.buffer or select.select([self.socket], [], [], left)[0]:
                self.deadline = time.monotonic() + 15
                self._next()

    def _next(self) -> dict:
        try:
            reply = json.loads(self._receive())
        except ValueError as problem:
            raise BrowserProblem("The browser gave an unexpected answer.") from problem
        if not isinstance(reply, dict):
            return {}
        method, given = reply.get("method"), reply.get("params") or {}
        if self.watch and method:
            self.watch(method, given)
        if self.signs and method:
            self.signs.heard(method, given)
        if method in NEWS and len(self.news) < 500:
            self.news.append(reply)
        elif method == "Page.javascriptDialogOpening" and self.boxes:
            self._answer_box(given)
        elif method == "Page.screencastFrame":
            self._tell("Page.screencastFrameAck", sessionId=given.get("sessionId"))
            if self.stream is not None:
                drawn = (given.get("metadata") or {}).get("timestamp") if self.exact else None
                at = drawn - time.time() + time.monotonic() if drawn else time.monotonic()
                self.stream.append((at, given.get("data")))
                if len(self.stream) > 300:     # a page that never stands still
                    del self.stream[1:-1:2]
        return reply

    def _tell(self, method: str, **given) -> None:
        """Ask for something without waiting for the answer."""
        self._send(1, json.dumps({"id": 0, "method": method, "params": given}).encode())

    def _answer_box(self, box: dict) -> None:
        """The page stands still until its box is answered. This does not wait for a reply."""
        told = len(self.box_notes) < MOST_BOXES
        agree = (self.boxes == "ok" or box.get("type") == "alert") and told      # never agree to something without telling
        if len(self.box_notes) == MOST_BOXES:
            self.box_notes.append("The page opened even more pop-up boxes. All of those were answered with Cancel.")
        if told:
            self.box_notes.append(f'The page opened a pop-up box ({box.get("type")}): "{quoted(box.get("message"))[:300]}". '
                                  f'It was answered with {"OK" if agree else "Cancel"}.')
        self._tell("Page.handleJavaScriptDialog", accept=agree)

    def site(self) -> str:
        """Which website the tab is on right now, such as https://example.com."""
        return str(self._run("location.origin") or "")

    def on_one_site(self, look) -> tuple:
        """What `look` gives and the website it was seen on, which must not change meanwhile."""
        for _ in range(3):
            before, seen = self.site(), look()
            if self.site() == before:
                return seen, before
        raise BrowserProblem("The tab keeps going to other websites. Look again in a moment.")

    def moved(self) -> str:
        """The website the tab went to, if that is not the one the AI last saw."""
        now = self.site() if self.home else ""
        return now if now and now not in same_site(self.home) else ""

    def _run(self, script: str, seconds: float = 15, whole: bool = False):
        """What a script gives. All words in it come from the page, so they are made harmless unless `whole`."""
        result = self.call("Runtime.evaluate", seconds, expression=script, awaitPromise=True,
                           returnByValue=True)
        if "exceptionDetails" in result:
            raise BrowserProblem("The page did not let itself be read.")
        value = result.get("result", {}).get("value")
        return value if whole else tame(value)

    # ---- looks -----------------------------------------------------------
    def wake(self) -> None:
        """Let a hidden or covered tab run as if it were on screen, until this connection closes.

        Browsers nearly stop such tabs, and many sites load a video only once its tab is seen.
        Nothing moves on the person's screen.
        """
        self.call("Emulation.setFocusEmulationEnabled", enabled=True)
        self.call("Page.stopScreencast")
        # A hidden page that stands still draws nothing, and a picture would wait for that forever.
        # Asking for a (tiny, unused) stream keeps it drawing
        self.call("Page.startScreencast", format="jpeg", quality=1, maxWidth=16, maxHeight=16, everyNthFrame=1000)

    def start_stream(self) -> None:
        """Let the browser send a picture each time the page changes, so that nothing brief is missed."""
        self.call("Page.stopScreencast")
        self.stream, give_up = [], time.monotonic() + 3
        self.call("Page.startScreencast", format="jpeg", quality=80, maxWidth=1280, maxHeight=1280)
        if self.signs:
            while not self.stream and time.monotonic() < give_up:
                self.listen(0.02)
            return
        self.listen(0.2)                       # the first picture comes at once, but not on a busy computer
        while not self.stream and time.monotonic() < give_up:       # without it, nothing brief can be recognised
            self.listen(0.1)

    def picture(self) -> np.ndarray:
        """What the tab shows right now."""
        for seconds in (4, 15):
            try:
                return decode(self.call("Page.captureScreenshot", seconds, format="png",
                                        optimizeForSpeed=True).get("data"))
            except NoAnswer:                   # the page fell asleep, for example as another tab closed
                if seconds == 15:
                    raise
                self.wake()

    def transcript(self, length: float | None = None) -> list[tuple[float, str]]:
        """What was said, if the page shows a transcript with times. The person or AI opens that panel."""
        said = find_transcript(self._run("document.body ? document.body.innerText.slice(0, 5000000) : ''", whole=True) or "", length)
        if said or not length or length > FEW_LINES_UP_TO:     # a few lines of a long video are a list that is still loading
            return said
        return find_transcript(self._run(TRANSCRIPT_LINES, whole=True) or "", length, fewest=1)

    def show_transcript(self) -> bool | None:
        """Open the list of what is said. None when this site can have one but shows no button (yet)."""
        try:
            return self._run(SHOW_TRANSCRIPT)
        except LinkLost:
            raise
        except BrowserProblem:
            return False

    def video_state(self) -> dict | None:
        return self._run(VIDEO_STATE)

    def skip_advert(self) -> bool:
        """Press the site's own Skip button, if it shows one that can be pressed."""
        place = self._run(ADVERT_SKIP)
        if not isinstance(place, dict):
            self._run(ADVERT_GO)
            return False
        for kind, more in (("mouseMoved", {}), ("mousePressed", {"button": "left", "buttons": 1, "clickCount": 1}),
                           ("mouseReleased", {"button": "left", "clickCount": 1})):
            self.call("Input.dispatchMouseEvent", type=kind, x=place["x"], y=place["y"], **more)
        return True

    def restore_video(self, state: dict) -> None:
        self._run(f"{VIDEO_RESTORE}({json.dumps(state['at'])}, {json.dumps(bool(state['paused']))})")

    def video_look(self, t: float, size: tuple[int, int] = (0, 0)) -> tuple[np.ndarray, int]:
        """The frame of the page's main video at a time, and how many pixels wide it really played.

        Pass the (width, height) of an earlier look to get the same size, because sites change quality.
        """
        found = self._run(f"{VIDEO_LOOK}({float(t)!r}, {int(size[0])}, {int(size[1])}, {json.dumps(bool(size[0]))})", 45, whole=True) or {}
        problem = found.get("problem")
        if problem == "advert":
            raise AdvertPlaying("An advert is playing. Let it finish, then try again.")
        if problem == "late":
            raise VideoNotReady("The video did not load in time.")
        if problem == "locked":
            raise VideoLocked("This site does not let its video be read directly.")
        if problem:
            raise BrowserProblem({
                "none": "There is no video on that page.",
                "protected": "That video is copy-protected, so ChangeView leaves it alone.",
                "end": f"The video is only {found.get('duration') or 0:.0f} seconds long.",
            }.get(problem, "The video could not be read."))
        return decode(found.get("data")), int(found.get("sharp") or 0)


def tame(value):
    """Words from a page, without line breaks and invisible signs: with those, a page could write lines that look like
    ChangeView's own or the person's. Also shortened, because one name can be a book."""
    if isinstance(value, str):
        return UNSEEN.sub(" ", value)[:MOST_WORDS]
    if isinstance(value, list):
        return [tame(v) for v in value]
    if isinstance(value, dict):
        return {k: tame(v) for k, v in value.items()}
    return value


def quoted(words: object) -> str:
    """Words from a page to put between quotation marks, which they cannot end themselves."""
    return tame(str(words)).replace('"', "”")


def same_site(origin: str) -> list[str]:
    """The addresses that count as one website: with and without www, and its move to https."""
    kind, _, host = origin.partition("://")
    bare = host.removeprefix("www.")
    return [f"{k}://{h}" for k in dict.fromkeys((kind, "https")) for h in (bare, "www." + bare)]


FEW_LINES_UP_TO = 600          # seconds


def find_transcript(text: str, length: float | None = None, fewest: int = 20) -> list[tuple[float, str]]:
    """The longest run of times that go up, with the words after each. Chapter lists are too sparse to count.
    Times past the video's `length` end a run: they are the lengths of other videos, listed right below it."""
    stamp = re.compile(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\s+(\S.*))?")
    best: list[tuple[float, str]] = []
    run: list[tuple[float, str]] = []
    for line in map(str.strip, text.split("\n")):
        found = stamp.fullmatch(line)
        if found:
            t = int(found[1] or 0) * 3600.0 + int(found[2]) * 60 + int(found[3])
            if run and (t < run[-1][0] or length is not None and t > length):
                best, run = max(best, run, key=len), []
            if length is not None and t > length:
                continue
            run.append((t, found[4] or ""))
        elif line and run and not run[-1][1]:
            # Some sites repeat the time in words for screen readers
            if not re.fullmatch(r"(\d+ (hours?|minutes?|seconds?)(, | and )?)+", line):
                run[-1] = (run[-1][0], line)   # one line only, so the rest of the page stays out
    best = [(t, words) for t, words in max(best, run, key=len) if words]
    if length is None and len(best) > 20:      # the lengths of the videos listed below can go on where the words end
        steps = sorted(b[0] - a[0] for a, b in zip(best, best[1:]))
        usual = max(60.0, 8 * steps[len(steps) // 2])
        for place in range(len(best) - 1, max(len(best) - 9, 20) - 1, -1):
            if best[place][0] - best[place - 1][0] > usual:
                best = best[:place]
    best = [(t, tame(words)) for t, words in best]
    if len(best) < fewest or fewest > 1 and best[-1][0] - best[0][0] >= 40 * len(best):    # too few or too far apart
        return []
    return best


def decode(data: str | None) -> np.ndarray:
    raw = np.frombuffer(base64.b64decode(data or ""), np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR) if raw.size else None
    if image is None:
        raise BrowserProblem("The browser sent no picture. The tab may be hidden or minimized.")
    return image


# ---- opening a browser that can be connected to --------------------------
def find_browser() -> str | None:
    if sys.platform == "win32":
        roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        for end in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                    r"BraveSoftware\Brave-Browser\Application\brave.exe"):
            for root in roots:
                if root and (Path(root) / end).is_file():
                    return str(Path(root) / end)
        return None
    if sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"):
            path = Path(f"/Applications/{name}.app/Contents/MacOS/{name}")
            if path.is_file():
                return str(path)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def open_browser(address: str = "", port: int = PORT, profile: Path | None = None,
                 extra: tuple[str, ...] = ()) -> subprocess.Popen:
    """Open a separate browser window, with its own empty profile, that ChangeView can connect to."""
    if address and urlsplit(address).scheme not in ("http", "https"):
        raise ValueError("The address must start with https:// or http://")
    program = find_browser()
    if not program:
        raise RuntimeError("Chrome, Edge or Chromium was not found on this computer.")
    try:
        socket.create_connection((HOST, port), timeout=1).close()
    except OSError:
        pass
    else:                                      # it would be taken for the new window, whoever it belongs to
        raise RuntimeError(f"Something is already open on port {port}. If that is the window you opened for ChangeView before, go on "
                           "using it, or close it first. Otherwise choose another port with --port.")
    profile = profile or Path.home() / ".changeview" / "browser"
    private_folder(profile)
    started = subprocess.Popen(
        [program, f"--remote-debugging-port={port}", f"--remote-debugging-address={HOST}",
         f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", *extra,
         address or "about:blank"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    give_up = time.monotonic() + START_SECONDS
    while time.monotonic() < give_up:
        try:
            list_tabs(port)
            return started
        except BrowserProblem:
            time.sleep(0.2)
    raise RuntimeError(f"The browser did not answer on port {port}. Another program may be using that "
                       "port, so try another with --port.")
