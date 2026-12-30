"""Only the parts of a page that a question is about.

A results page easily holds 5,000 letters of which one line is the answer, and an AI pays for all of them again at every later step. Given the
words it looks for, it gets the places with them, together with what belongs to each, and the names of what it can use next.
"""

from __future__ import annotations

import re
import unicodedata

SMALL = 1200            # letters. A shorter text is sent whole
MOST_PLACES = 10
MOST_AROUND = 9         # lines that belong to one place
USES = re.compile(r'^(?:New: |Now: |In view: )?(?!text\b|heading\b|row\b|link\b|links\b|button\b|drawing\b|image\b)[a-z][a-z -]* "', re.I)      # fields, menus, tick boxes
WAYS_ON = re.compile(r'\b(?:next|more|all|search|submit|apply|update|show|load|download|results?|page \d+|data|plot|go)\b', re.I)
MOST_USES = 24


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def fits(line: str, wanted: list[list[str]]) -> bool:
    """Whether a line has all words of one of the things looked for. A word may go on (cat finds cats), a number may not (12 is not 120)."""
    said = plain(line)
    return any(words and all(re.search(rf"(?<![^\W_]){re.escape(w)}" + (r"(?![^\W_])" if w.isdigit() else ""), said) for w in words) for words in wanted)


def words_of(find: list[str]) -> list[list[str]]:
    return [w for f in find if (w := re.findall(r"[^\W_]+", plain(f)))]


def section(lines: list[str], at: int) -> range:
    """What belongs to a line: in a table its row alone, otherwise the part under the same heading."""
    if lines[at].startswith("row "):
        return range(at, at + 1)
    head = lambda n: lines[n].removeprefix("New: ").startswith("heading ")
    first = at
    while first > 0 and at - first < MOST_AROUND // 2 and not head(first) and not lines[first - 1].startswith("row "):
        first -= 1
    last = at + 1
    while last < len(lines) and last - first < MOST_AROUND and not head(last) and not lines[last].startswith("row "):
        last += 1
    return range(first, last)


def passage(names: list[str], wanted: list[list[str]], most: int = 2) -> str:
    """What stands around the words that were found, in one line. An AI was told "found" without it, and answered that the page had no such thing."""
    parts, last = [], -1
    hits = [n for n, name in enumerate(names) if fits(name, wanted)]
    for n in hits:
        if n < last:
            continue
        if len(parts) == most:
            break
        last = min(len(names), n + 5)
        parts.append(" | ".join(cut(name, wanted) for name in names[max(0, n - 2):last]))
    more = len([n for n in hits if n >= last])
    return " ... ".join(parts) + (f" (and in {more} more places)" if more else "")


def cut(name: str, wanted: list[list[str]], most: int = 160) -> str:
    """A long text around the words, not only its beginning."""
    if len(name) <= most:
        return name
    at = min((p for words in wanted for w in words if (p := name.casefold().find(w)) >= 0), default=0)
    first = max(0, at - most // 2)
    return ("..." if first else "") + name[first:first + most].strip() + ("..." if first + most < len(name) else "")


def fit(text: str, find: list[str], told: bool = False) -> str:
    """The parts of a page's text with the words looked for. The whole text if it is short or none of them is in it.

    With `told`, a step has shown the place with the words already. Then only what can be used next is left to say."""
    wanted = words_of(find)
    if not wanted or len(text) <= SMALL:
        return text
    first, *lines = text.split("\n")           # the first line says what this is
    hits = [n for n, line in enumerate(lines) if fits(line, wanted)]
    if not hits and told:
        uses = [line for line in lines if USES.match(line) or len(line) < 60 and re.match(r"(?:New: )?(?:link|button) ", line) and WAYS_ON.search(line)]
        return (f"{len(lines)} other lines of the page are not shown, they do not have the words you gave; look_at_tab with start_over gives all."
                + ("\nAlso on the page, to use: " + "; ".join(line[:90] for line in uses[:MOST_USES]) if uses else ""))
    if not hits:
        return f"None of the words you gave is on the page: {', '.join(find)[:120]}. So here is all of it.\n{text}"
    keep: set[int] = set()
    for n in hits[:MOST_PLACES * 3]:
        if n not in keep and len(keep) < MOST_PLACES * MOST_AROUND:
            keep |= set(section(lines, n))
    rows = [n for n in keep if lines[n].startswith("row ")]
    for n in rows:                             # the names of the columns
        top = n
        while top > 0 and lines[top - 1].startswith("row "):
            top -= 1
        keep.add(top)
    uses = [n for n, line in enumerate(lines) if n not in keep and (USES.match(line) or len(line) < 60 and re.match(r"(?:New: )?(?:link|button) ", line) and WAYS_ON.search(line))]
    out, last = [], -1
    for n in sorted(keep):
        if n != last + 1 and out:
            out.append("...")
        out.append(lines[n])
        last = n
    shown = "\n".join(out)
    if uses:
        shown += "\nAlso on the page, to use: " + "; ".join(lines[n][:90] for n in uses[:MOST_USES]) + (f"; and {len(uses) - MOST_USES} more" if len(uses) > MOST_USES else "")
    left = len(lines) - len(keep) - min(len(uses), MOST_USES)
    more = len([n for n in hits if n not in keep])
    if len(shown) > 0.8 * len(text):
        return text
    return (f"Only the parts with the words you gave" + (f" ({more} more places have them too)" if more else "") + f". {left} other lines are not shown; look_at_tab with start_over gives all.\n" + shown)
