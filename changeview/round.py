"""The automatic round of the checking mode: tries what only changes the view of a page, and puts it back.

Choice lists, tick boxes, searches and the button that clears them, outside of forms. An AI needed a step for each of these, and reread
everything before it every time. What sends, saves, buys or deletes is never touched: that stays with the AI and the person.
"""

from __future__ import annotations

import re

from .browser import BrowserProblem, LinkLost, NoAnswer
from .checks import TOOLS, as_read
from .web import WebStep

MOST_CHOICES, MOST_CONTROLS, MOST_LINE, MOST_ITEM = 8, 14, 230, 70
HARMLESS = "(() => {" + TOOLS + r"""
  const word = e => tidy([e.getAttribute('aria-label'), worded(e.labels?.[0], 'textContent'), e.placeholder, e.name, e.id].filter(Boolean)[0]).slice(0, 60);
  const looks = e => /search|find|filter|query/i.test([e.type, e.name, e.id, e.placeholder, e.getAttribute('aria-label'), worded(e.labels?.[0], 'textContent'), e.getAttribute('role')].join(' '));
  const ok = e => { const b = e.getBoundingClientRect(); return !e.disabled && !e.readOnly && b.width > 0 && b.height > 0 && seen(e); };
  const inForm = e => { const d = e.closest('dialog,[role=dialog]'); if (d) return true; const f = e.closest('form'); if (!f) return false;
    const other = [...f.querySelectorAll('input,textarea')].filter(x => !/^(hidden|submit|button|checkbox|radio|search|range)$/.test(x.type) && !looks(x)); return other.length > 0 || f.method === 'post'; };
  const all = every('select,input,button,[role=button]').filter(ok).filter(e => !inForm(e)), out = [];
  for (const e of all) { const t = tag(e), n = number(e);
    if (t === 'SELECT' && !e.multiple) out.push({kind: 'list', n, name: word(e), now: tidy(e.selectedOptions[0]?.textContent), choices: [...e.options].filter(o => !o.disabled).map(o => tidy(o.textContent))});
    else if (t === 'INPUT' && e.type === 'checkbox') out.push({kind: 'box', n, name: word(e), now: e.checked ? 'on' : 'off'});
    else if (t === 'INPUT' && /^(search|text)$/.test(e.type) && looks(e)) out.push({kind: 'search', n, name: word(e), now: e.value});
    else if (/^(BUTTON|INPUT)$/.test(t) || e.getAttribute('role') === 'button') { const s = tidy(e.textContent || e.value || word(e)); if (/^(clear|reset)\b/i.test(s) && !/cart|basket|data|history|account|password|order/i.test(s) && s.length < 30) out.push({kind: 'clear', n, name: s, now: ''}); } }
  return {items: out, titles: every('h2,h3,h4,h5,[class*=title i],[class*=name i],td:first-child').filter(ok).map(e => tidy(e.textContent)).filter(s => /[a-z]{4}/i.test(s) && s.length < 70).slice(0, 60)}; })()""".replace("\\\\b", "\\b")


def short(text: str, most: int = MOST_LINE) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " ..."


def words_to_try(titles: list[str]) -> list[str]:
    """A word of something that is on the page, as it may be typed, and two of its words."""
    for title in titles:
        words = [w for w in re.findall(r"[^\W\d_]{4,}", title)]
        if len(words) >= 2 and titles.count(title) == 1:
            return [words[0].lower(), words[0].capitalize(), f"{words[0].lower()} {words[1].lower()}"]
    return []


def first_of(listed: dict | None) -> str:
    """How many things are in the list now, and what the first ones say. Enough to see whether a choice did what it says."""
    if not listed or not listed["items"]:
        return ""
    items = as_read(listed["items"])
    return "first: " + " / ".join(short(" | ".join(str(v) for v in i["cols"].values()) or i["text"], MOST_ITEM) for i in items[:3])


def automatic_round(hands) -> list[str]:
    """What each harmless control of this page did, one line each. Everything is put back at the end."""
    link, out = hands.link, []
    found = link._run(HARMLESS) or {}
    start = hands.look_over()
    items, address = found.get("items", [])[:MOST_CONTROLS], start["url"]
    hands.notebook.round |= {i["name"] for i in items if i.get("name")}
    main = next((number for number, one in start["lists"].items() if one is start["best"]), None)
    lists, boxes = [i for i in items if i["kind"] == "list"], [i for i in items if i["kind"] == "box"]
    searches, clears = [i for i in items if i["kind"] == "search"][:1], [i for i in items if i["kind"] == "clear"][:1]

    def put(item: dict, value: str) -> str:
        """The effect of one value, or what went wrong."""
        try:
            said = hands.take(WebStep(do="click", n=item["n"]) if item["kind"] == "clear" else WebStep(do="set", n=item["n"], text=value))
        except (LinkLost, NoAnswer):
            raise
        except BrowserProblem as problem:
            return f"could not be used: {problem}"
        if elsewhere := hands.elsewhere():
            raise BrowserProblem(elsewhere)
        facts = [str(f) for f in getattr(said, "facts", [])]
        effect = short("; ".join([p for p in (getattr(said, "rest", str(said)), *facts) if p]))
        return "; ".join(p for p in (effect, first_of(hands.look_over(False)["lists"].get(main))) if p) or ("no change was seen" if main is None else "nothing is listed")

    def back(item: dict) -> None:
        put(item, item["now"])

    for item in lists:
        lines = [f'  "{short(c, 50)}": {put(item, c)}' for c in item["choices"][:MOST_CHOICES] if c != item["now"]]
        out += [f'List "{item["name"]}" (was "{item["now"]}"):', *lines]
        if len(item["choices"]) > MOST_CHOICES:
            out.append(f"  {len(item['choices']) - MOST_CHOICES} more choices were not tried.")
        back(item)
    for item in boxes:
        other = "off" if item["now"] == "on" else "on"
        out.append(f'Box "{item["name"]}" {other}: {put(item, other)}')
        back(item)
    tried = words_to_try(found.get("titles", []))
    for item in searches:
        out.append(f'Search "{item["name"]}":')
        out += [f'  {word!r}: {put(item, word)}' for word in [*tried, "zzqx"]]
        back(item)
    if clears and (lists or boxes or searches):
        for item in lists:
            if other := next((c for c in item["choices"] if c != item["now"]), None):
                put(item, other)
        for item in boxes:
            put(item, "off" if item["now"] == "on" else "on")
        for item in searches:
            put(item, tried[0] if tried else "a")
        effect = put(clears[0], "")
        now = {i["n"]: i["now"] for i in (link._run(HARMLESS) or {}).get("items", [])}
        left = [f'"{i["name"]}" is still "{now[i["n"]]}"' for i in lists + boxes + searches if not re.search(r"sort|order", i["name"], re.I) and i["n"] in now and now[i["n"]] != i["now"]]
        out.append(f'Button "{clears[0]["name"]}" after changing all of them: ' + ("; ".join(left) if left else "all filters are as at the start") + f" ({short(effect, 90)})")
        for item in lists + boxes + searches:
            if now.get(item["n"], item["now"]) != item["now"]:
                back(item)
    if hands.look_over()["url"] != address:
        out.append("The address of the page is not what it was before the round.")
    return out or ["There is no list, tick box or search outside of a form on this page."]
