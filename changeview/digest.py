"""A whole long recording as text an AI reads once: everything said, and what the screen added to it.

Reading costs an AI the same again at every later step, so this is as small as it can be while still
answering most questions by itself. Speech is kept in full. Words on screen are kept when they are real
words, were not shown just before, and say something the speech around them did not.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from .backup import clock
from .overview import readable

STEP = 30                        # seconds of the recording under one time mark
NEARBY = 75                      # speech this close to a line on screen can make it old news
RECENT = 90                      # a line shown again within this many seconds is not new
MOST_COUNTS = 3                  # changes of a number in the same words that are told within that time
LONG_AGO = 600                   # the very same words count as new again after this many seconds
SCREEN_SHARE = 0.15              # room for words on screen that is always there, as a share of the speech
WHOLE = 45_000                   # tokens up to which words on screen may fill the text when speech is shorter
LEAST_MORE = 300                 # letters left out of one stretch before that is worth saying
SHORT = 45                       # a shorter line is a heading, label, bullet or caption, not running text
FURNITURE = 0.2                 # words read in more than this share of all looks belong to the program, not to the moment
SORTED = 1                       # raise this when lines are chosen in another way, so that older files are not used
PART_LETTERS = 44_000            # one part, for apps that put longer answers into a file


@dataclass
class Line:
    t: float
    text: str
    x: int
    y: int
    height: int
    words: list[str]
    width: int = 0
    worth: float = 0.0       # how much it adds to the speech
    telling: int = 0         # names and numbers in it that were not said


def words_of(text: str) -> list[str]:
    """Words that carry meaning: three letters or more, or a number."""
    return [w for w in re.findall(r"[^\W_]+", text.lower()) if len(w) >= 3 or w.isdigit()]


def cost(text: str) -> int:
    """Tokens as Claude 5 models count them, measured on real answers: capitals, digits and symbols are dear."""
    capitals = sum(len(w) for w in re.findall(r"[A-Z]{2,}", text))
    dense = sum(not (c.isalpha() or c.isspace()) for c in text)
    return round((len(text) - capitals - dense) / 3.2 + capitals / 1.3 + dense)


def calm(text: str) -> str:
    """HEADINGS IN CAPITALS cost an AI twice as many tokens as the same words written normally."""
    return re.sub(r"[^\W\d_]{3,}", lambda w: w.group().capitalize() if w.group().isupper() else w.group(), text)


def brief(text: str) -> str:
    """Speech without 'the', 'a' and sounds of hesitation, for very long recordings. Nothing else goes: without
    'was', 'he was fired' would say the opposite."""
    return " ".join(re.sub(r"(?<![\w'-])(?:[Tt]he|[Aa]n|a|[Uu]m+|[Uu]h+|[Ee]rm?)(?![\w'-])[,.]?(?=\s)", "", text + " ").split())


def stem(word: str) -> str:
    return word if word.isdigit() else word[:5]


def wordlike(word: str) -> bool:
    """Long enough, only letters, and with vowels between the consonants."""
    return len(word) >= 4 and word.isalpha() and not re.search(r"[^aeiouy]{5}|(.)\1\1", word) \
        and bool(re.search(r"[aeiouy]", word))


def short_clock(t: float) -> str:
    return clock(t)[:-2]


def real_lines(rows: list[tuple], spoken: set[str]) -> list[Line]:
    """Lines a person could read. A text reader also 'reads' faces and scenery, as scraps of letters.

    A word counts as real when it was also said, was read the same way in another line, or is built
    like a word.
    """
    lines = [Line(t, calm(" ".join(text.split())), x or 0, y or 0, h or 0, words_of(text), w or 0)
             for t, text, x, y, w, h in rows if readable(text)]
    read: dict[str, int] = {}
    for line in lines:
        for word in set(line.words):
            read[word] = read.get(word, 0) + 1
    known = lambda w: w.isdigit() or stem(w) in spoken or read[w] > 1 or wordlike(w)
    # Scraps are short, so a long line needs fewer known words
    return [line for line in lines
            if line.words and sum(map(known, line.words)) >= (0.4 if len(line.words) >= 6 else 0.6) * len(line.words)
            and (len(line.words) > 1 or len(line.text) >= 4)]


def new_lines(lines: list[Line]) -> list[Line]:
    """Without lines that were on screen a moment ago, also when they were read slightly differently.

    Another number in the same words is news, such as a total that rose. One that keeps changing, such as a clock, is told now and then."""
    kept, shown_before, counted = [], {}, {}
    recent: dict[tuple, tuple[float, set[str], str]] = {}      # the words of a line: (last time, words, letters), once each
    here: dict[tuple, tuple[float, set[str], str]] = {}        # those of the look being gone through
    now = None
    for line in lines:                         # tens of thousands, nearly all of them words that are still there
        if line.t != now:
            recent.update(here)
            recent = {key: r for key, r in recent.items() if line.t - r[0] <= RECENT}
            here, now = {}, line.t
        letters = "".join(line.words)
        again = line.t - shown_before.get(letters, -LONG_AGO) < LONG_AGO
        mine = set(line.words)
        if not again:
            enough, long = 0.7 * len(mine), len(letters) >= 6
            alike = [other for _, other, read in recent.values()
                     if len(mine & other) >= enough or (long and letters in read)]
            again = bool(alike)
            numbers, said = {w for w in mine if w.isdigit()}, " ".join(w for w in line.words if not w.isdigit())
            if again and said and numbers and not any(numbers <= other for other in alike):
                told = [t for t in counted.get(said, []) if line.t - t <= RECENT]
                again = len(told) >= MOST_COUNTS
                counted[said] = told if again else told + [line.t]
        here[tuple(line.words)] = line.t, mine, letters
        shown_before[letters] = line.t
        if not again:
            kept.append(line)
    return kept


def weigh(lines: list[Line], speech: list[tuple[float, str]]) -> None:
    """How much a line adds to the speech: words not said around that time, names and numbers most."""
    said_ever = {stem(w) for _, text in speech for w in words_of(text)}
    stems = [(t, {stem(w) for w in words_of(text)}) for t, text in speech]
    first = 0
    for line in lines:
        while first < len(stems) and stems[first][0] < line.t - NEARBY:
            first += 1
        nearby, at = set(), first
        while at < len(stems) and stems[at][0] <= line.t + NEARBY:
            nearby |= stems[at][1]
            at += 1
        unsaid = [w for w in line.words if stem(w) not in nearby]
        if len(unsaid) >= 0.3 * len(line.words):
            line.telling = sum(1 for w in unsaid if w.isdigit() or stem(w) not in said_ever)
            line.worth = len(unsaid) + line.telling + (1 if line.height >= 24 else 0)


def within(lines: list[Line], tokens: int) -> list[Line]:
    """The lines to show when not all of them fit.

    Headings go first, because they tell what is on screen in few words. Then labels, bullets and captions.
    Of long running text, such as a quoted article, only the lines with most unsaid names and numbers follow.
    """
    if sum(cost(line.text) + 2 for line in lines) <= tokens:
        return [line for line in lines if line.worth > 0]
    big = max((line.y + line.height for line in lines), default=0) / 30         # of the height of the screen
    dense = lambda line: line.worth / (len(line.text) + 8)
    heads = sorted((l for l in lines if l.height >= big and l.worth > 0), key=dense, reverse=True)
    short = sorted((l for l in lines if len(l.text) < SHORT and l.worth > 0), key=dense, reverse=True)
    long = sorted((l for l in lines if len(l.text) >= SHORT and l.telling), key=lambda l: l.telling / len(l.text),
                  reverse=True)
    chosen, used = {}, 0
    for line in heads + short + long:
        if id(line) not in chosen and used + cost(line.text) + 2 <= tokens:
            chosen[id(line)] = line
            used += cost(line.text) + 2
    return sorted(chosen.values(), key=lambda l: (l.t, l.y, l.x))


def joined(lines: list[Line]) -> str:
    """Lines of one paragraph run on, everything else is set apart."""
    text, last = "", None
    for line in lines:
        same = last is not None and last.t == line.t and 0 <= line.y - last.y <= 2.2 * max(last.height, 12) \
            and abs(line.x - last.x) < 60
        text += (" " if same else " / " if text else "") + line.text
        last = line
    return text


@dataclass
class Digest:
    text: str
    speech_tokens: int
    screen_tokens: int
    shortened: bool              # speech is without its small words
    left_out: int                # letters of screen words that did not fit
    step: float                  # seconds between two looks at the recording

    def parts(self) -> list[str]:
        """The same text in pieces small enough for any app, cut between time marks."""
        pieces, piece = [], ""
        for block in re.split(r"(?m)^(?=\[)", self.text):
            if piece and len(piece) + len(block) > PART_LETTERS:
                pieces.append(piece)
                piece = ""
            piece += block
        return pieces + [piece]


def read_backup(folder: Path) -> tuple[list, list[Line], list[float]]:
    """(speech, readable lines on screen, times the recording was looked at)"""
    db = sqlite3.connect(Path(folder) / "backup" / "index.db")
    try:
        speech = db.execute("SELECT t, text FROM entries WHERE kind = 'speech' ORDER BY t, id").fetchall()
        rows = db.execute("SELECT t, text, x, y, w, h FROM entries WHERE kind = 'screen text' "
                          "ORDER BY t, y, x").fetchall()
        looks = [t for t, in db.execute("SELECT t FROM entries WHERE kind = 'thumbnail' ORDER BY t")]
    finally:
        db.close()
    spoken = {stem(w) for _, text in speech for w in words_of(text)}
    return speech, real_lines(rows, spoken), looks


def all_words(lines: list[Line], start: float, end: float) -> str:
    """Everything readable on screen in a stretch, each line once, for a closer look."""
    return joined(new_lines([line for line in lines if start <= line.t <= end]))


def where_shown(lines: list[Line], words: str) -> list[Line]:
    """Every time these words came on screen: the last look of each stay, when most is filled in."""
    wanted, found, last = "".join(words_of(words)) or words.lower().strip(), [], None
    for line in lines:
        if wanted and wanted in "".join(line.words):
            if last is not None and line.t - last.t > RECENT / 3:
                found.append(last)
            last = line
    return found + ([last] if last else [])


TIME = re.compile(r"(?:\d{1,2}:)?\d{1,3}:\d{2}")


def to_seconds(mark: str) -> int:
    seconds = 0
    for part in mark.strip().split(":"):
        seconds = 60 * seconds + int(part)
    return seconds


def passages(text: str, words: list[str], most: int = 6) -> str:
    """The half minutes of a digest that fit these words best, each with the one after it, for an AI with one question.

    Without the one after it, an AI missed 'I recommend' right behind the found words and said there was no recommendation."""
    blocks = [(block, {stem(w) for w in words_of(block)}, block.lower()) for block in re.split(r"(?m)^(?=\[)", text) if block.strip()]
    times = {to_seconds(w) // STEP for w in words if TIME.fullmatch(w.strip())}       # an AI also gives times it was asked about
    wanted = [(phrase.lower().strip(), {stem(w) for w in words_of(phrase)}) for phrase in words if not TIME.fullmatch(phrase.strip())]
    stems = set().union(*(s for _, s in wanted)) if wanted else set()
    rare = {s: 1 / n for s in stems if (n := sum(s in there for _, there, _ in blocks))}     # a word that is everywhere says little
    points = [(sum(rare.get(s, 0) for s in stems & there) + sum(1 for phrase, _ in wanted if " " in phrase and phrase in low)
               + (2 if to_seconds(blocks[n][0][1:].partition("]")[0]) // STEP in times else 0), -n)
              for n, (_, there, low) in enumerate(blocks)]
    best = {-n for score, n in sorted(points, reverse=True)[:most] if score > 0}
    best = sorted(best | {n + 1 for n in best if n + 1 < len(blocks)})

    def fitting(block: str) -> str:            # what was said in full, of the words on screen only those asked for
        said, mark, screen = block.partition("\nON SCREEN: ")
        shown = [part for part in screen.strip().split(" / ") if stems & {stem(w) for w in words_of(part)}]
        return said.rstrip() + (mark + " / ".join(shown) if shown else "") + "\n"
    return "".join(fitting(blocks[n][0]) for n in best)


def without_furniture(lines: list[Line], looks: int) -> list[Line]:
    """Without the words that are on screen nearly all the time, such as the menus of a program."""
    seen: dict[str, set[float]] = {}
    for line in lines:
        seen.setdefault("".join(line.words), set()).add(line.t)
    return [line for line in lines if len(seen["".join(line.words)]) <= max(FURNITURE * looks, 3)]


Backup = tuple[list, list[Line], list[float], list[Line]]


def sorted_backup(folder: Path, finished: bool = False) -> Backup:
    """What read_backup gives, and of its lines the new ones.

    Sorting hours of video takes seconds, so of a finished recording it is kept in a file beside the backup."""
    source, kept = Path(folder) / "backup" / "index.db", Path(folder) / "backup" / "sorted.json"
    now = source.stat()
    stamp = [SORTED, now.st_size, now.st_mtime_ns]
    if finished:
        try:
            had = json.loads(kept.read_text(encoding="utf-8"))
            if had["stamp"] == stamp:
                lines = [Line(*line) for line in had["lines"]]
                return [tuple(said) for said in had["speech"]], lines, had["looks"], [lines[i] for i in had["new"]]
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            pass                               # not there yet, or not usable: sorted again below
    speech, lines, looks = read_backup(folder)
    new = new_lines(lines)
    if finished:
        places = {id(line): i for i, line in enumerate(lines)}
        rows = [(l.t, l.text, l.x, l.y, l.height, l.words, l.width) for l in lines]
        writing = kept.with_name(f"sorted-{os.getpid()}.tmp")
        try:
            writing.write_text(json.dumps({"stamp": stamp, "speech": speech, "lines": rows, "looks": looks,
                                           "new": [places[id(line)] for line in new]}), encoding="utf-8")
            writing.replace(kept)
        except OSError:                        # a full or locked drive only costs the time next time
            writing.unlink(missing_ok=True)
    return speech, lines, looks, new


def digest(folder: Path, duration: float, screen_room: int | None = None, backup: Backup | None = None) -> Digest:
    """screen_room: least tokens for words on screen, when they may not fill the text up to WHOLE."""
    speech, _, looks, new = backup or sorted_backup(folder)
    lines = [replace(line) for line in new]    # copies, because each is given its worth below
    weigh(lines, speech)
    said = sum(cost(text) for _, text in speech)
    room = WHOLE - (1 + SCREEN_SHARE) * said if screen_room is None else screen_room
    kept = within(lines, int(max(SCREEN_SHARE * said, room)))
    shown_ids = {id(line) for line in kept}
    missing = [line for line in lines if line.worth > 0 and id(line) not in shown_ids]
    lines = kept
    shorten = said > WHOLE

    blocks, said_size, shown_size = [], 0, 0
    s = l = m = 0
    for start in range(0, int(duration) + 1, STEP):
        said, shown, more = [], [], 0
        while s < len(speech) and speech[s][0] < start + STEP:
            said.append(brief(speech[s][1]) if shorten else " ".join(speech[s][1].split()))
            s += 1
        while l < len(lines) and lines[l].t < start + STEP:
            shown.append(lines[l])
            l += 1
        while m < len(missing) and missing[m].t < start + STEP:
            more += len(missing[m].text)
            m += 1
        if not said and not shown and not more:
            continue
        block = f"[{short_clock(start)}]"
        if said:
            block += " " + " ".join(said)
            said_size += cost(" ".join(said)) + 5
        if shown or more >= LEAST_MORE:
            on_screen = joined(shown) + (f" (+{more} letters)" if more >= LEAST_MORE else "")
            block += "\nON SCREEN: " + on_screen.strip()
            shown_size += cost(on_screen) + 4
        blocks.append(block)
    step = (looks[-1] - looks[0]) / (len(looks) - 1) if len(looks) > 1 else STEP
    return Digest("\n".join(blocks) + "\n", said_size, shown_size, shorten, sum(len(line.text) for line in missing), step)
