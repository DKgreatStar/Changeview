"""Generates screens whose exact contents are known after every change.

The screen is an 8x8 board of cards. Each card has a name, a price and a status.
Because the program makes every change itself, change-detector mistakes cannot
affect the result.
"""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..config import Config
from ..detector import ChangeDetector, cover_words

WIDTH, HEIGHT = 1920, 1080
ROWS = COLS = 8
LEFT, TOP, GAP = 60, 70, 12
CARD_W = (WIDTH - LEFT - 30 - GAP * (COLS - 1)) // COLS
CARD_H = (HEIGHT - TOP - 30 - GAP * (ROWS - 1)) // ROWS

NAMES = ("Harbor Willow Copper Maple Falcon Juniper Quartz Saffron Tundra Velvet Walnut Zephyr Amber "
         "Birch Cobalt Dahlia Ember Fjord Garnet Hazel Indigo Jasper Kelp Lotus Marble Nectar Onyx "
         "Pepper Quill Raven Sierra Topaz Umber Violet Wren Yarrow Acorn Basil Cedar Dune Elm Fern "
         "Ginger Heron Iris Jade Koala Lemon Mango Nickel Olive Poppy Rowan Slate Thyme Urchin Vista "
         "Wicker Yucca Zinnia Aspen Bison Clover Daisy Eagle Flint Grove Holly Ivory Lilac Moss "
         "Nutmeg Otter Plum Robin Sage Tulip Unity Vine Wheat").split()
STATUSES = {"Open": (27, 122, 68), "Paused": (166, 92, 0), "Closed": (176, 42, 55), "Draft": (84, 92, 108)}
KINDS = ("replace", "add", "remove", "move", "mixed")


@dataclass
class Card:
    name: str
    price: int
    status: str


@dataclass
class Change:
    step: int
    kind: str                       # replace, add, remove or move
    name: str
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    detail: str = ""


State = dict[tuple[int, int], Card]


def _font_file(bold: bool) -> str:
    import matplotlib                # ships the same fonts on every computer
    folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    return str(folder / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"))


@lru_cache
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(_font_file(bold), size)


def card_box(place: tuple[int, int]) -> tuple[int, int, int, int]:
    row, col = place
    return LEFT + col * (CARD_W + GAP), TOP + row * (CARD_H + GAP), CARD_W, CARD_H


def draw(state: State) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), (244, 245, 247))
    d = ImageDraw.Draw(image)
    d.text((LEFT, 12), "Inventory board", font=font(24, True), fill=(30, 34, 42))
    for i in range(COLS):
        x, _, w, _ = card_box((0, i))
        d.text((x + w / 2, 56), f"Column {i + 1}", font=font(15), fill=(96, 103, 116), anchor="mm")
        _, y, _, h = card_box((i, 0))
        d.text((30, y + h / 2), f"R{i + 1}", font=font(17), fill=(96, 103, 116), anchor="mm")
    for row in range(ROWS):
        for col in range(COLS):
            x, y, w, h = card_box((row, col))
            card = state.get((row, col))
            if not card:
                d.rectangle((x, y, x + w, y + h), outline=(222, 225, 230))
                continue
            d.rectangle((x, y, x + w, y + h), fill="white", outline=(196, 201, 210))
            d.text((x + 12, y + 8), card.name, font=font(20, True), fill=(30, 34, 42))
            d.text((x + 12, y + 38), f"${card.price}", font=font(24), fill=(30, 34, 42))
            d.text((x + 12, y + 74), card.status, font=font(18), fill=STATUSES[card.status])
    return image


CROP_STYLES = {"context": (224, 112), "tight": (28, 28)}     # smallest crop, width and height


def changed_boxes(before: Image.Image, after: Image.Image, places: list, style: str):
    """Exact changed areas, one per card, cropped the way the real software does it."""
    if style == "card":
        return [(x, y, w + 1, h + 1) for x, y, w, h in map(card_box, places)]
    old, new = np.asarray(before), np.asarray(after)
    detector = ChangeDetector(Config(crop_padding=12 if style == "context" else 4,
                                     min_crop_width=CROP_STYLES[style][0],
                                     min_crop_height=CROP_STYLES[style][1]))
    boxes = []
    for place in places:
        x, y, w, h = card_box(place)
        a, b = old[y:y + h + 1, x:x + w + 1], new[y:y + h + 1, x:x + w + 1]
        ys, xs = np.nonzero(np.abs(a.astype(int) - b).max(axis=2) > 8)
        if not len(xs):
            continue
        exact = (x + int(xs.min()), y + int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1)
        boxes.append(detector.pad(cover_words(new[:, :, ::-1].copy(), exact), WIDTH, HEIGHT))
    return boxes


@dataclass
class Sequence:
    id: str
    kind: str
    states: list[State]              # states[n] is the truth after n changes
    changes: list[Change]            # changes[n] turns states[n] into states[n + 1]

    def picture(self, step: int) -> Image.Image:
        return draw(self.states[step])


START_CARDS = {"replace": 24, "add": 6, "remove": 60, "move": 24, "mixed": 30}


def make_sequence(kind: str, number: int, steps: int, seed: int,
                  crop_style: str = "context") -> Sequence:
    """One recording. `replace` keeps hitting the same eight cards, so values are overwritten often."""
    rng = random.Random(f"{seed}-{kind}-{number}")
    names = rng.sample(NAMES, len(NAMES))
    places = [(r, c) for r in range(ROWS) for c in range(COLS)]
    rng.shuffle(places)
    used_prices: set[int] = set()

    def new_price() -> int:
        # Never reuse a price, so an outdated answer can be recognised for certain
        while True:
            price = rng.randint(100, 999)
            if price not in used_prices:
                used_prices.add(price)
                return price

    def new_card() -> Card:
        return Card(names.pop(), new_price(), rng.choice(list(STATUSES)))

    state: State = {place: new_card() for place in places[:START_CARDS[kind]]}
    hot = [card.name for card in list(state.values())[:8]]
    states, changes = [copy.deepcopy(state)], []
    before = draw(state)
    for step in range(1, steps + 1):
        what = kind
        if kind == "mixed":
            options = ["replace", "replace", "move"]
            options += ["add"] if names and len(state) < 60 else []
            options += ["remove"] if len(state) > 12 else []
            what = rng.choice(options)
        empty = [p for p in places if p not in state]
        if what == "replace":
            choices = [p for p, c in state.items() if c.name in hot] or list(state)
            place = rng.choice(choices)
            card = state[place]
            if rng.random() < 0.75:
                old, card.price = card.price, new_price()
                detail = f"price {old} to {card.price}"
            else:
                old = card.status
                card.status = rng.choice([s for s in STATUSES if s != old])
                detail = f"status {old} to {card.status}"
            touched, name = [place], card.name
        elif what == "add":
            place = rng.choice(empty)
            state[place] = new_card()
            touched, name, detail = [place], state[place].name, "added"
        elif what == "remove":
            place = rng.choice(list(state))
            name, touched, detail = state.pop(place).name, [place], "removed"
        else:
            place, target = rng.choice(list(state)), rng.choice(empty)
            state[target] = state.pop(place)
            touched, name, detail = [place, target], state[target].name, f"{place} to {target}"
        after = draw(state)
        boxes = changed_boxes(before, after, touched, crop_style)
        changes.append(Change(step, what, name, boxes, detail))
        states.append(copy.deepcopy(state))
        before = after
    return Sequence(f"{kind}-{number:02d}", kind, states, changes)


# ---- questions ------------------------------------------------------------
@dataclass
class Question:
    text: str
    answer: str
    about: str                       # price, status, exists, where or place
    target: str
    outdated: list[str]              # answers that used to be right
    times_changed: int               # how often the target changed so far
    steps_since: int                 # changes since the target last changed (-1 = never)


def _find(state: State, name: str):
    return next(((p, c) for p, c in state.items() if c.name == name), (None, None))


def _fact(state: State, about: str, name: str, place: tuple[int, int] | None) -> str | None:
    """The true answer to a question, for the screen as it was at one moment."""
    if about == "place":
        card = state.get(place)
        return card.name if card else None
    where, card = _find(state, name)
    if about == "exists":
        return "yes" if card else "no"
    if not card:
        return None
    return {"price": str(card.price), "status": card.status,
            "where": f"R{where[0] + 1} C{where[1] + 1}"}[about]


WORDING = {
    "exists": "Is a card named {name} on the screen now? (yes or no)",
    "price": "What is the price on the {name} card now? (number only)",
    "status": "What is the status on the {name} card now? (one word)",
    "where": "Which row and column is the {name} card in now? (like R2 C5)",
    "place": "Which card name is at row {row}, column {col} now? (one word)",
}


def make_questions(sequence: Sequence, step: int, count: int, seed: int) -> list[Question]:
    """Questions about the screen as it is now: about two changed facts for each unchanged one."""
    rng = random.Random(f"{seed}-{sequence.id}-{step}")
    history = sequence.states[:step + 1]
    present = [c.name for c in history[-1].values()]
    touched = list(dict.fromkeys(c.name for c in sequence.changes[:step]))
    kinds = {"replace": ["price", "price", "status"], "add": ["price", "exists", "place"],
             "remove": ["exists"], "move": ["where", "place"],
             "mixed": ["price", "status", "exists", "where", "place"]}[sequence.kind]
    questions: list[Question] = []
    seen: set[str] = set()
    for attempt in range(count * 40):
        if len(questions) == count:
            break
        about = rng.choice(kinds)
        want_changed = len(questions) % 3 != 2
        pool = touched if want_changed else present
        name = rng.choice(pool or present)
        place = _find(history[-1], name)[0]
        if place is None and about != "exists":
            continue
        # Count changes to this exact fact, not to anything else on the same card
        facts = [_fact(s, about, name, place) for s in history]
        moments = [i for i in range(1, len(facts)) if facts[i] != facts[i - 1]]
        if bool(moments) != want_changed and attempt < count * 25:
            continue
        text = WORDING[about].format(name=name, row=(place or (0,))[0] + 1, col=(place or (0, 0))[1] + 1)
        if text in seen:
            continue
        seen.add(text)
        outdated = sorted({f for f in facts if f is not None and f != facts[-1]})
        questions.append(Question(text, facts[-1], about, name, outdated, len(moments),
                                  step - moments[-1] if moments else -1))
    return questions
