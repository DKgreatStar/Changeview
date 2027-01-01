"""Use a web page and see what each action changed, in one step.

Only used when the server was started with --allow-control. The scripts are fixed, and nothing the AI
writes is ever run as code.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Literal

import cv2
import numpy as np
from pydantic import BaseModel, Field

from . import calm
from .browser import BrowserProblem, LinkLost, NoAnswer, TabLink, decode, tame
from .motion import Camera, Move, moving_things, strongest

SETTLE_SECONDS, LONGEST_SETTLE = 0.8, 4.0
LATE_SECONDS = 2.0       # without any change, while the page itself says that something is still to come
WATCH_MOVING, MOVING_LOOKS = 0.4, 6      # seconds, and the looks used from them, to measure movement
KEYS = {"enter": ("Enter", 13, "\r"), "tab": ("Tab", 9, ""), "escape": ("Escape", 27, ""),
        "backspace": ("Backspace", 8, ""), "delete": ("Delete", 46, ""), "space": (" ", 32, " "),
        "up": ("ArrowUp", 38, ""), "down": ("ArrowDown", 40, ""), "left": ("ArrowLeft", 37, ""),
        "right": ("ArrowRight", 39, ""), "home": ("Home", 36, ""), "end": ("End", 35, ""),
        "pageup": ("PageUp", 33, ""), "pagedown": ("PageDown", 34, "")}
OTHER_SITE = "the tab is on another website now, {}. Decide whether that is right before you go on there"
HELD = {"alt": 1, "ctrl": 2, "cmd": 4, "shift": 8}


class Step(BaseModel):
    do: Literal["click", "double_click", "move", "drag", "type", "key", "scroll", "wait"]
    x: float = Field(0, description="Small-picture position, for click, double_click, move, drag and scroll")
    y: float = 0
    to_x: float = Field(0, description="Where a drag ends")
    to_y: float = 0
    text: str = Field("", description="For type: the text. For key: a key such as enter, tab or ctrl+a")
    amount: float = Field(0, description="For scroll: small-picture pixels, positive is down. For wait: seconds")


# A field that hides what is in it, or did so before its "show" button was pressed, or is meant for such things
SECRET = r"""const secretly = e => { const mark = Symbol.for('changeview secret'), dots = getComputedStyle(e).webkitTextSecurity;
    if (e.type === 'password') e[mark] = true;
    if (/^(INPUT|TEXTAREA)$/i.test(e.tagName) && typeof e.value === 'string' && e.value) {        // many sites do not mark the fields for a bank card
        const names = [e.name, e.id, e.placeholder, e.getAttribute('aria-label'), ...(e.getAttribute('aria-labelledby') || '').split(' ').map(i => i && e.getRootNode().getElementById?.(i)?.textContent), ...[...e.labels || []].map(l => l.textContent)].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2');
        const digits = e.value.replace(/[\s-]/g, ''), sum = [...digits].reverse().reduce((s, d, i) => s + (i % 2 ? d * 2 - (d > 4) * 9 : +d), 0);
        if (/^(4\d{12}(\d{3}){0,2}|(5\d|2[2-7])\d{14}|3[47]\d{13}|3[0568]\d{12,14}|6\d{15,18})$/.test(digits) && sum % 10 === 0 || /^\d{12,}$/.test(digits) && /(^|[^a-z])card[\s_-]*(number|num|no)([^a-z]|$)|(^|[^a-z])pan([^a-z]|$)/i.test(names) && !/library|member|loyalty|gift/i.test(names)
            || /^\d{3,4}$/.test(digits) && /(^|[^a-z])(cvc|cvv|cvn|csc)2?([^a-z]|$)|security[\s_-]*code|card[\s_-]*(verification|code)/i.test(names)) return true; }
    return !!e[mark] || !!dots && dots !== 'none' || /\b(cc-number|cc-csc|one-time-code|current-password|new-password)\b/.test(e.getAttribute('autocomplete') || ''); };"""

WHAT_IS_AT = """((x, y) => {
  let e = document.elementFromPoint(x, y);
  while (e && e.shadowRoot) { const n = e.shadowRoot.elementFromPoint(x, y); if (!n || n === e) break; e = n; }
  if (!e) return 'nothing';
  const c = e.closest('a,button,input,select,textarea,label,summary,[role],[onclick]') || e;
  SECRET
  const secret = secretly(c);
  const list = c.tagName.toUpperCase() === 'SELECT', named = c.labels && c.labels[0] ? c.labels[0].cloneNode(true) : null;
  if (named) for (const x of named.querySelectorAll('select')) x.remove();
  const name = (c.getAttribute('aria-label') || (list ? named && named.textContent || c.name : secret ? '' : c.innerText || c.placeholder || c.value) || c.title || '');
  const kind = list ? 'list' : c.getAttribute('role') || (c.tagName.toUpperCase() === 'INPUT' ? c.type + ' field' : c.tagName.toUpperCase() === 'A' ? 'link' : c.tagName.toLowerCase());
  return `${kind} "${name.replace(/"/g, '”').trim().replace(/\\s+/g, ' ').slice(0, 60)}"`
    + (c.disabled ? ' (disabled)' : '');
})""".replace("SECRET", SECRET)

# Native lists and date fields ignore ordinary clicks and typing from outside, so their value is set directly
GIVE = r"""const give = (e, value) => {
    const tidy = s => (s ?? '').replace(/\s+/g, ' ').trim().toLowerCase(), type = (e.type || '').toLowerCase(), wanted = tidy(value);
    const tell = () => { e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); };
    const like = {date: '2026-12-31', time: '14:30', 'datetime-local': '2026-12-31T14:30', month: '2026-12', week: '2026-W52', range: 'a number', color: '#1a73e8'}[type];
    const list = e.tagName.toUpperCase() === 'SELECT'; if (!list && !(e.tagName.toUpperCase() === 'INPUT' && like)) return null;
    if (e.disabled || e.readOnly) return {problem: 'cannot be changed'};
    e.focus({preventScroll: true});          // as for a person: the next key goes to this field, not to the one before
    if (list) { const o = [...e.options].filter(p => !p.disabled), same = o.filter(p => tidy(p.text) === wanted), begins = o.filter(p => tidy(p.text).startsWith(wanted)), one = same[0] || (wanted && begins.length === 1 ? begins[0] : null);
      if (!one) return {problem: `has no choice "${value}". It has: ` + o.slice(0, 15).map(p => p.text.trim()).join(', ') + (o.length > 15 ? ` and ${o.length - 15} more` : '')};
      if (!e.multiple) e.value = one.value; one.selected = true; tell(); return {done: true, now: one.text.trim()}; }
    const before = e.value, put = v => Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(e, v);
    put(value); if (value && !e.value || ['range', 'color'].includes(type) && tidy(e.value) !== wanted) { const got = e.value; put(before); return {problem: `did not accept "${value}"` + (type === 'range' ? `, the nearest is ${got}` : `. Write it like ${like}`)}; }
    tell(); return {done: true, now: e.value + (e.validity.valid ? '' : `, but the page says: ${e.validationMessage}`)}; };"""

GIVE_ACTIVE = """((value) => { GIVE
  let e = document.activeElement; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  return e ? give(e, value) : null; })""".replace("GIVE", GIVE)

# A native list opens outside the page, where it can be neither seen nor clicked. So it is only made ready
OPEN_LIST = """((x, y) => { const e = document.elementFromPoint(x, y), s = e && e.closest('select');
  if (!s || s.multiple || s.size > 1 || s.disabled) return null;
  s.focus(); return [...s.options].slice(0, 15).map(o => o.text.trim()).join(', ') + (s.options.length > 15 ? `, and ${s.options.length - 15} more` : ''); })"""

# Enter or space would open that list out of sight, and the next enter would then pick whatever is marked in it
LIST_HAS_CURSOR = """(() => { let e = document.activeElement; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  return !!e && e.tagName.toUpperCase() === 'SELECT' && !e.multiple && e.size < 2; })()"""

# How light a color is, and which one is behind a text. The checking mode of the web mode measures with it too
CONTRAST = """  const parts = c => { const m = c.match(/[\\d.]+/g); return m && c.startsWith('rgb') ? m.map(Number) : null; };
  const light = ([r, g, b]) => { const f = v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const behind = e => { for (let n = e; n; n = n.parentElement) { const s = getComputedStyle(n);
      if (s.backgroundImage !== 'none') return null; const c = parts(s.backgroundColor);
      if (!c) return null; if (c.length < 4 || c[3] === 1) return c; if (c[3] > 0) return null; } return [255, 255, 255]; };
"""

# Things a person would trip over that can be measured, so no AI has to look for them
CHECK = """(() => {
  const found = [], seen = new Set(), W = innerWidth, H = innerHeight;
  const name = e => ((e.getAttribute('aria-label') || e.innerText || e.placeholder || e.alt || e.name || e.id || '')
    .trim().replace(/\\s+/g, ' ').slice(0, 50));
  const add = (kind, e, detail = '') => {
    const r = e.getBoundingClientRect(), key = kind + name(e) + Math.round(r.top) + Math.round(r.left);
    if (seen.has(key)) return; seen.add(key);
    found.push({kind, what: e.tagName.toLowerCase(), name: name(e), detail, x: r.left, y: r.top, w: r.width, h: r.height});
  };
  const shown = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility === 'visible' && s.opacity > 0.05; };
CONTRAST  for (const e of [...document.querySelectorAll('body *')].slice(0, 8000)) {
    if (!shown(e)) continue;
    const s = getComputedStyle(e);
    const own = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    if (own && !e.closest('[disabled]')) {
      const size = parseFloat(s.fontSize), fore = parts(s.color), back = behind(e);
      if (fore && back && !(fore.length > 3 && fore[3] < 1)) {
        const [hi, lo] = [light(fore), light(back)].sort((a, b) => b - a), ratio = (hi + 0.05) / (lo + 0.05);
        const large = size >= 24 || size >= 18.66 && s.fontWeight >= 700;
        if (ratio < (large ? 3 : 4.5)) add('hard to read: low contrast', e, ratio.toFixed(1) + ' to 1');
      }
      if (size < 11) add('hard to read: tiny text', e, size + 'px');
      if (e.scrollWidth > e.clientWidth + 2 && s.overflowX !== 'visible' && s.overflowX !== 'auto' && s.overflowX !== 'scroll')
        add('text is cut off', e);
    }
    if (e.matches('a[href],button,input:not([type=hidden]),select,textarea,[role=button],[onclick]')) {
      const r = e.getBoundingClientRect();
      if (Math.min(r.width, r.height) < 24 && s.display !== 'inline' && !(e.labels && e.labels.length))
        add('small to click or tap', e, `${Math.round(r.width)}x${Math.round(r.height)}px`);
      if (e.matches('input:not([type=submit]):not([type=button]),select,textarea')) {
        if (!(e.labels && e.labels.length) && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby') && !e.title)
          add('field without a label', e);
      } else if (!name(e) && !e.title && !e.querySelector('img[alt]:not([alt=""]),svg title')) add('button or link without a name', e);
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (x > 0 && y > 0 && x < W && y < H && !e.disabled) { const top = document.elementFromPoint(x, y);
        if (top && !e.contains(top) && !top.contains(e) && !(e.labels && [...e.labels].some(l => l.contains(top))))
          add('covered by something else', e, 'by ' + (name(top) || top.tagName.toLowerCase())); }
    }
    if (e.tagName.toUpperCase() === 'IMG' && e.complete && !e.naturalWidth && e.getAttribute('src')) add('picture did not load', e);
  }
  const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  return {found: found.slice(0, 60), more: Math.max(0, found.length - 60), wide: wide > 2 ? wide : 0, width: W, height: H};
})()""".replace("CONTRAST", CONTRAST)


@dataclass
class Outcome:
    notes: list[str]                       # what each step landed on
    final: np.ndarray
    flashed: list[tuple[float, np.ndarray]]   # areas that showed something and lost it again
    moves: list[Move] = field(default_factory=list)
    camera: Camera | None = None


class Hands:
    PICK = "type its text now, without clicking again"

    def __init__(self, link: TabLink, picture_width: int, small_scale: float):
        view = link._run("innerWidth") or picture_width
        self.link, self.width = link, picture_width
        link.call("Page.enable")               # tells about pop-up boxes
        self.factor = small_scale * view / picture_width     # small-picture pixels to page pixels

    def _mouse(self, kind: str, x: float, y: float, **more) -> None:
        self.link.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

    def _click(self, x: float, y: float, times: int = 1) -> None:
        self._mouse("mouseMoved", x, y)
        for n in range(1, times + 1):
            self._mouse("mousePressed", x, y, button="left", buttons=1, clickCount=n)
            self._mouse("mouseReleased", x, y, button="left", clickCount=n)

    def _key(self, wanted: str) -> None:
        *held, name = [p.strip().lower() for p in wanted.split("+")] if wanted != "+" else ["+"]
        if len(name) > 1:                      # page_down, ArrowDown, Return and Esc are clear enough
            name = name.replace("_", "").replace(" ", "").replace("-", "").removeprefix("arrow")
            name = {"return": "enter", "esc": "escape", "pgdn": "pagedown", "pgup": "pageup", "del": "delete"}.get(name, name)
        if any(h not in HELD for h in held) or not (name in KEYS or len(name) == 1):
            raise BrowserProblem(f"Unknown key {wanted!r}. Use a single character or one of: {', '.join(KEYS)}, "
                                 "with ctrl, shift, alt or cmd in front if needed, such as ctrl+a.")
        if held == ["alt"] and name in ("left", "right"):       # the browser's own keys for back and forward never reach it this way
            return self.link._run(f"setTimeout(() => history.{'back' if name == 'left' else 'forward'}(), 0), null")
        key, code, text = KEYS[name] if name in KEYS else (name, ord(name.upper()[0]), name)
        bits = sum(HELD[h] for h in held)
        given = {"key": key, "windowsVirtualKeyCode": code, "modifiers": bits}
        if name in KEYS and name != "space":
            given["code"] = key
        if text and not bits & 7:
            given["text"] = text
        if bits & 6 and name == "a":
            given["commands"] = ["selectAll"]
        self.link.call("Input.dispatchKeyEvent", type="keyDown", **given)
        given.pop("text", None), given.pop("commands", None)
        self.link.call("Input.dispatchKeyEvent", type="keyUp", **given)

    def _write(self, text: str) -> None:
        """Type into what has the cursor. The last letter is a real key press: some pages only listen for keys, and
        would not notice text that is simply put there."""
        last = text[-1:]
        if not last or not last.isprintable():
            return self.link.call("Input.insertText", text=text) if text else None
        if text[:-1]:
            self.link.call("Input.insertText", text=text[:-1])
        code = ord(last.upper()) if last.isascii() and (last.isalnum() or last == " ") else 0
        self.link.call("Input.dispatchKeyEvent", type="keyDown", key=last, text=last, windowsVirtualKeyCode=code)
        self.link.call("Input.dispatchKeyEvent", type="keyUp", key=last, windowsVirtualKeyCode=code)

    def take(self, step: Step) -> str:
        f = self.factor
        return self.do(step, step.x * f, step.y * f)

    def do(self, step: Step, x: float, y: float) -> str:
        """One step, at this position on the page."""
        f = self.factor
        if step.do in ("click", "double_click", "move", "drag"):
            on = self.link._run(f"{WHAT_IS_AT}({x!r}, {y!r})")
            if step.do == "move":
                self._mouse("mouseMoved", x, y)
            elif step.do == "drag":
                self._mouse("mouseMoved", x, y)
                self._mouse("mousePressed", x, y, button="left", buttons=1, clickCount=1)
                for part in (0.3, 0.7, 1):
                    self._mouse("mouseMoved", x + (step.to_x * f - x) * part, y + (step.to_y * f - y) * part,
                                button="left", buttons=1)
                self._mouse("mouseReleased", step.to_x * f, step.to_y * f, button="left", clickCount=1)
            else:
                choices = self.link._run(f"{OPEN_LIST}({x!r}, {y!r})")
                if choices is not None:
                    return f"{step.do} on {on}. Its choices: {choices}. To pick one, {self.PICK}"
                self._click(x, y, 2 if step.do == "double_click" else 1)
            return f"{step.do} on {on}"
        if step.do == "type":
            given = self.link._run(f"{GIVE_ACTIVE}({json.dumps(step.text)})")
            if given:
                if "problem" in given:
                    raise BrowserProblem(f"The field with the cursor {given['problem']}")
                return f"set to {given['now'] or 'nothing'}"
            self._write(step.text)
            return f"typed {len(step.text)} characters"
        if step.do == "key":
            if step.text.lower().split("+")[-1].strip() in ("enter", "return", "space", " ") and self.link._run(LIST_HAS_CURSOR):
                return f"{step.text} was not pressed: the cursor is on a list, which keeps what was chosen"
            self._key(step.text)
            return f"pressed {step.text}"
        self._mouse("mouseWheel", x or 10, y or 10, deltaX=0, deltaY=step.amount * f)
        return "scrolled"

    def take_all(self, steps: list[Step]) -> tuple[list[str], list[float]]:
        """Every step in order. Gives what each landed on and when it began."""
        link, notes, starts = self.link, [], []
        for step in steps:
            if step.do == "wait":              # a wait belongs to the action before it
                link.listen(min(10.0, max(0.0, step.amount)))
                continue
            link.listen(0.05)
            if elsewhere := self.elsewhere():
                notes.append(elsewhere)
                break
            starts.append(time.monotonic())
            notes.append(self.take(step))
        return notes, starts

    def elsewhere(self) -> str:
        """Why not to go on, when the tab shows another website than the one the steps were meant for."""
        give_up = time.monotonic() + 5
        while True:
            try:
                now = self.link.moved()
                break
            except (LinkLost, NoAnswer):
                raise
            except BrowserProblem:             # just between two pages
                if time.monotonic() > give_up:
                    return "STOPPED: the tab does not say which website it is on. The steps from here on were not done"
                time.sleep(0.1)
        return f"STOPPED: {OTHER_SITE.format(now)}. The steps from here on were not done" if now else ""

    def run(self, steps: list[Step], moving: bool = False) -> Outcome:
        """Take the steps, then watch until the page is calm. With `moving`, only long enough to measure
        how things move."""
        link = self.link
        link.start_stream()
        notes, starts = self.take_all(steps)
        if moving:
            link.exact, link.stream = True, []
            link.listen(WATCH_MOVING)
            frames, link.stream = link.stream, None
            looks = [(t, decode(data)) for t, data in spread(frames, MOVING_LOOKS)]
            camera, moves = moving_things(looks)
            if not looks:                      # nothing was drawn, so nothing moves
                return Outcome(notes or ["waited"], link.picture(), [])
            final = looks[-1][1]               # the picture the numbers belong to
            size = self.width / final.shape[1]
            if size != 1:
                final = cv2.resize(final, (self.width, round(final.shape[0] * size)))
            return Outcome(notes or ["waited"], final, [], [m.resized(size) for m in moves],
                           camera and Camera(camera.right * size, camera.down * size))
        done, seen, changed = time.monotonic(), None, time.monotonic()
        while time.monotonic() - changed < (LATE_SECONDS if calm.waits(link) else SETTLE_SECONDS) and time.monotonic() - done < LONGEST_SETTLE:
            link.listen(0.05 if getattr(link, "signs", None) else 0.1)
            if link.stream:
                now = decode(link.stream[-1][1])
                if seen is not None and not nearly_same(now, seen):
                    changed = time.monotonic()
                seen = now
            if time.monotonic() - changed > 0.12 and calm.sure(link):
                break
        final, stream = link.picture(), link.stream
        link.stream = None
        frames = [(t, decode(data)) for t, data in stream]
        flashed = []
        for i, start in enumerate(starts):     # each action with the pictures up to the next one
            end = starts[i + 1] if i + 1 < len(starts) else float("inf")
            earlier = [f for f in frames if f[0] <= start][-1:]
            during = [(t - starts[0], image) for t, image in frames if start < t <= end]
            if earlier and len(during) > 1:
                flashed += find_flashes([(0.0, earlier[0][1])] + during)
        return Outcome(notes or ["waited"], final, flashed[-3:])


def spread(frames: list, count: int) -> list:
    """Up to `count` pictures, spread evenly in time, each at least 40 milliseconds after the one before."""
    if not frames:
        return []
    first, last, chosen = frames[0][0], frames[-1][0], []
    for k in range(count):
        wanted = first + (last - first) * k / (count - 1)
        near = min(frames, key=lambda f: abs(f[0] - wanted))
        if not chosen or near[0] - chosen[-1][0] >= 0.04:
            chosen.append(near)
    return chosen


def nearly_same(a: np.ndarray, b: np.ndarray) -> bool:
    """True when only something as small as a blinking text cursor differs."""
    if a.shape != b.shape:
        return False
    return cv2.countNonZero(strongest(a, b, 24)) < 150


def find_flashes(frames: list[tuple[float, np.ndarray]]) -> list[tuple[float, np.ndarray]]:
    """The area that differed most from both the start and the end: an error that vanished, a jump in the
    layout."""
    first, last = frames[0][1], frames[-1][1]
    best, most = None, 0
    if first.shape != last.shape:
        return []
    height, width = first.shape[:2]
    for t, image in frames[1:-1]:
        if image.shape != first.shape:
            continue
        mask = strongest(image, first, 40) & strongest(image, last, 40)
        amount = cv2.countNonZero(mask)
        if amount > max(most, 300):            # smaller: a cursor, a pressed button, soft edges
            x, y, w, h = cv2.boundingRect(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)))
            if w * h < 0.6 * width * height:
                best, most = (t, image[max(0, y - 8):y + h + 8, max(0, x - 8):x + w + 8]), amount
    return [best] if best else []


def check_page(link: TabLink, picture_width: int, small_scale: float) -> str:
    """Measured design problems, as short text."""
    result = link._run(CHECK) or {}
    factor = small_scale * result.get("width", picture_width) / picture_width
    groups: dict[str, list[str]] = {}
    for f in result.get("found", []):
        where = f"x={f['x'] / factor:.0f}, y={f['y'] / factor:.0f}" if 0 <= f["y"] < result["height"] else \
            ("further down" if f["y"] > 0 else "further up")
        detail = f", {f['detail']}" if f["detail"] else ""
        groups.setdefault(f["kind"], []).append(f'{f["what"]} "{f["name"]}" ({where}{detail})')
    lines = [f"{kind}: " + "; ".join(items[:12]) + (f"; and {len(items) - 12} more" if len(items) > 12 else "")
             for kind, items in groups.items()]
    if result.get("wide"):
        lines.append(f"the page is {result['wide']:.0f} pixels wider than the window, so it scrolls sideways")
    if result.get("more"):
        lines.append(f"{result['more']} more findings were left out")
    return "\n".join(lines) or "No measurable problems found."


def page_problems(link: TabLink, since: float) -> tuple[list[str], float]:
    """Errors the page reported itself, after a moment in the browser's own clock (milliseconds)."""
    link.news = []
    link.call("Runtime.enable")
    link.call("Log.enable")
    link._run("1")                         # what was waiting arrives before this answer
    return read_news(link, since)


def read_news(link: TabLink, since: float) -> tuple[list[str], float]:
    found, latest = {}, since
    for item in link.news:
        method, p = item.get("method"), item.get("params", {})
        text, t = "", 0.0
        if method == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            t = p.get("timestamp", 0)
            text = "script error: " + str((d.get("exception") or {}).get("description") or d.get("text")).split("\n")[0]
        elif method == "Runtime.consoleAPICalled" and p.get("type") in ("error", "assert"):
            t = p.get("timestamp", 0)
            text = "console error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
        elif method == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
            entry = p["entry"]
            t = entry.get("timestamp", 0)
            text = f"{entry.get('source')} error: {entry.get('text')} {str(entry.get('url') or '').split('?')[0]}"
        if text and t > since:
            found[tame(text).strip()[:200]] = True
            latest = max(latest, t)
    return list(found)[:12], latest
