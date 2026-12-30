"""A desktop app's window as short text: what it shows, what can be clicked and where. Later looks give only what changed."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .uia import Control

SKIP = {"scrollbar", "thumb", "title bar", "tooltip", "line"}
HOLDERS = {"window", "pane", "custom", "group", "toolbar", "status bar", "menubar", "tabs", "list", "tree", "table", "grid", "header", "document"}
PLURAL = {"button": "buttons", "split button": "buttons", "menu item": "menus", "tab": "tabs", "tree item": "tree", "item": "items",
          "text": "text", "link": "links", "column": "columns", "image": "pictures"}
GENERIC = {"more options", "open", "filter dropdown", "drop down", "dropdown", "show menu"}       # the small arrow of a control
MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069\ufeff\ufffc"))
LONGEST, MOST_LETTERS = 160, 14_000


@dataclass(frozen=True)
class Piece:
    """One thing in the window. Pieces of one group share a line."""
    group: str
    text: str
    place: str = ""
    alone: str = field(default="", compare=False)       # how it is said without the lines around it, when it alone has changed

    def __str__(self) -> str:
        return self.text + self.place


def clean(text: str, longest: int = LONGEST) -> str:
    text = re.sub(r"\s+", " ", text.translate(MARKS)).strip()
    return text if len(text) <= longest else text[:longest] + "..."


def seen(c: Control) -> bool:
    return not c.hidden and c.box[2] > 1 and c.box[3] > 1


def at(c: Control) -> str:
    x, y, w, h = c.box
    return f" @{x + w // 2},{y + h // 2}"


def below(c: Control) -> list[Control]:
    return [x for child in c.children if child.kind not in SKIP for x in (child, *below(child))]


def state(c: Control) -> str:
    said = [w for w, true in (("selected", c.selected), ("on", c.ticked == 1), ("off", c.ticked == 0 and c.kind == "checkbox"),
                              ("greyed out", not c.enabled), ("open", c.opened == 1 and c.kind != "window")) if true]
    return f" ({', '.join(said)})" if said else ""


def table(grid: Control, cells: list[Control]) -> list[Piece]:
    """Cells by their places: one line for each row, with the middle of each column once."""
    rows: dict[int, list[Control]] = {}
    for c in cells:
        rows.setdefault(c.box[1], []).append(c)
    columns: dict[int, int] = {}
    for c in cells:
        columns.setdefault(c.box[0], c.box[0] + c.box[2] // 2)
    top = min(rows)
    used = {c.box[0] for c in cells if c.box[1] != top and (c.value or not re.fullmatch(r"[\"']?[A-Z]{1,3}[\"']? ?\d+", c.name))}
    order = [x for x in sorted(columns) if used and x <= max(used)] or sorted(columns)
    heads = {c.box[0]: clean(c.name) for c in rows.get(min(rows), [])}
    numbered = all(clean(c.name or c.value).isdigit() for y in rows if y != top for c in rows[y] if c.box[0] == order[0])       # a spreadsheet's row numbers
    title = {x: heads.get(x) or str(n if numbered else n + 1) for n, x in enumerate(order)}
    out = [Piece("columns", f"{title[x]} x={columns[x]}") for n, x in enumerate(order) if n or not numbered]
    if numbered:
        out.append(Piece("columns", f"(the first number in each line is the row's own number, x={columns[order[0]]})"))
    names = {c.box[1]: clean(c.name) for c in below(grid) if c.kind in ("item", "header", "column") and c.box[0] < order[0] and seen(c)}
    for top in sorted(rows)[1:]:
        here = {c.box[0]: clean(c.value or ("" if re.fullmatch(r"[\"']?[A-Z]{1,3}[\"']? ?\d+", c.name) else c.name)) for c in rows[top]}
        last = max((n for n, x in enumerate(order) if here.get(x)), default=-1)
        if last < 0:
            continue
        chosen = [heads.get(c.box[0], "") for c in rows[top] if c.selected]
        start, y = f"{names.get(top, '')} y={top + rows[top][0].box[3] // 2}: ".lstrip(), top + rows[top][0].box[3] // 2
        end = f" (selected: {', '.join(chosen)})" if any(chosen) else ""
        parts = [here.get(x, "") if numbered and not n else f"{title[x]}: {here[x]} @{columns[x]},{y}" for n, x in enumerate(order[:last + 1]) if here.get(x)]
        out.append(Piece("", start + " | ".join(here.get(x, "") for x in order[:last + 1]) + end, alone=f"{'row ' if numbered else ''}{' | '.join(parts)}{end}"))
    return out


def read(window: Control) -> list[Piece]:
    """The window's pieces: what it holds first, its bars and buttons after that."""
    found = [p for c in window.children for p in pieces(c)]
    told: set[str] = set()                     # a page repeats the text of its document
    for p in found[:]:
        value = p.text.partition(" = ")[2]
        if len(value) > 60 and value in told:
            found.remove(p)
        told.add(value)
    rows = [p for p in found if p.group in ("", "columns", "text", "document", "fields")]
    return rows + [p for p in found if p not in set(rows)]


def drawn(window: Control) -> tuple[int, int, int, int] | None:
    """The largest part of the window that says nothing about itself, such as a slide or a painting. None when all is told."""
    everything = below(window)
    middles = [(c.box[0] + c.box[2] / 2, c.box[1] + c.box[3] / 2) for c in everything
               if seen(c) and c.kind not in SKIP | HOLDERS and (c.name or c.value) and not c.unread]
    left, top, width, height = window.box
    best, most = None, 0.15 * width * height
    for c in everything:
        x, y, w, h = c.box
        if c.kind not in HOLDERS | {"image"} or c.value or not seen(c) or w * h <= most:
            continue
        if any(seen(k) and k.kind not in SKIP for k in c.children) or sum(x + w * 0.1 < a < x + w * 0.9 and y + h * 0.1 < b < y + h * 0.9 for a, b in middles) >= 3:
            continue
        best, most = (x, y, w, h), w * h
    if best is None:
        return None
    x, y = max(best[0], left), max(best[1], top)
    return x, y, min(best[0] + best[2], left + width) - x, min(best[1] + best[3], top + height) - y


def pieces(c: Control, inside: str = "") -> list[Piece]:
    if c.kind in SKIP or not seen(c) and c.kind not in ("tree item",):
        return []
    name, value = clean(c.name), clean(c.value, 6000 if c.kind in ("document", "field", "custom", "pane") else LONGEST)
    if c.kind in ("grid", "table", "list"):
        cells = [x for x in below(c) if x.kind == "cell" and seen(x)]
        if len(cells) >= 4 and len({x.box[0] for x in cells}) > 1:
            return [Piece("", f"{name or c.kind}:")] + table(c, cells)
    parts = [x for x in c.children if seen(x) and x.kind in ("field", "text", "cell", "column")]
    if c.kind in ("item", "cell", "tree item") and len(parts) >= 2:                    # a row of a list
        told = [clean(x.value or x.name) for x in parts]
        rest = [p for x in c.children if x not in parts for p in pieces(x, name)]
        return [Piece("", (" | ".join(told) if name in told else " | ".join([name, *told])).strip(" |") + state(c), at(c)), *rest]
    if c.kind in HOLDERS and not (c.kind in ("document", "custom", "pane") and value):
        return [p for x in c.children for p in pieces(x, name or inside)]
    arrows = [x for x in c.children if seen(x) and clean(x.name).lower() in GENERIC]
    rest = [p for x in c.children if x not in arrows for p in pieces(x, name)
            if not (name and re.split(r" \(| = ", p.text)[0] in (name, f"{name} {value}")) and p.text != value]
    if not seen(c) or not name and not value:
        return rest
    if c.kind == "text":
        return [Piece("text", name or value)] + rest if name != inside else rest
    if c.kind == "image":
        return [Piece("pictures", name, at(c))] + rest if name != inside else rest
    shown = name if not value or value == name or c.kind == "button" else f"{name} = {value}" if name else value
    if c.unread and not value:
        shown += " (its text cannot be read here: use look_at_screen)"
    elif c.kind in ("field", "combobox", "password field", "document", "spinner") and not value:
        shown += " (empty)" if c.kind != "password field" else " (not read)"
    place = at(c) + (f" menu{at(arrows[0])}" if arrows else "")
    group = PLURAL.get(c.kind, "fields" if c.kind in ("field", "combobox", "password field", "spinner") else c.kind)
    return [Piece(group, shown + state(c), place)] + rest


def lines(found: list[Piece]) -> str:
    out, last = [], None
    for p in found:
        if p.group and p.group == last:
            out[-1] += f"; {p}"
        else:
            out.append(f"{p.group}: {p}" if p.group else str(p))
        last = p.group
    return "\n".join(out)


def whole(found: list[Piece], find: list[str] | None = None) -> str:
    if find:
        words = [w.lower().strip() for w in find if w.strip()]
        some = [p for p in found if any(w in f"{p.group} {p.text}".lower() for w in words)]
        if some:
            return lines(some) + "\n(Only what has these words. Without find you get the whole window.)"
        return "Nothing here has these words, so here is the whole window.\n" + whole(found)
    text = lines(found)
    if len(text) > MOST_LETTERS:
        text = text[:MOST_LETTERS].rsplit("\n", 1)[0] + "\n(The window holds more. Use find for the rest.)"
    return text


def difference(before: list[Piece], now: list[Piece]) -> str | None:
    """What is new and what is gone, or None when the whole window is clearer. An empty text means nothing changed."""
    was, are = Counter(before), Counter(now)
    new, gone = are - was, was - are
    if not new and not gone:
        return ""
    if sum(new.values()) + sum(gone.values()) > max(12, 0.6 * len(now)):
        return None
    kept = Counter(new)
    fresh = []
    for p in now:
        if kept[p] > 0:
            kept[p] -= 1
            fresh.append(Piece(p.group, p.alone, p.place) if p.alone else p)
    texts = {p.text for p in new}
    lost = [p for p in gone.elements() if p.text not in texts]                          # only moved: the new place is said
    out = [lines(fresh)] if fresh else []
    if lost:
        out.append("GONE: " + "; ".join(p.text for p in lost[:40]) + (f"; and {len(lost) - 40} more" if len(lost) > 40 else ""))
    return "\n".join(out)
