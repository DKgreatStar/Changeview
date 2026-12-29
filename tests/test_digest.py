"""A whole recording as text to read once."""

import time

from changeview import digest as dg
from changeview.backup import BackupStore

from test_changeview import screen


NAMES = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima".split()


def store(tmp_path, entries, looks=40, every=5):
    backup = BackupStore(tmp_path / "backup")
    for i in range(looks):
        backup.add_thumbnail(i * every, screen())
    for t, kind, text, *box in entries:
        backup.add(t, kind, text, box or (100, 100, 300, 20))
    backup.close()
    return tmp_path


def test_speech_is_complete_and_the_screen_adds_only_what_was_not_said(tmp_path):
    said = [(t, "speech", f"the company sold many games in year {t}") for t in range(0, 200, 10)]
    shown = [(20, "screen text", "The company sold many games"),               # only repeats the speech
             (20, "screen text", "Infogrames really wanted a presence here"),              # new, and still up a moment later
             (25, "screen text", "Infogrames really wanted a presence here"),
             (30, "screen text", "lnfogrames really wanted a  presence here"),             # the same, misread
             (35, "screen text", "xq zv ~~ kk"),                               # a face read as letters
             (130, "screen text", "Revenue 1997: 125 million")]
    whole = dg.digest(store(tmp_path, said + shown), 200)
    assert all(f"year {t}" in whole.text for t in range(0, 200, 10))
    assert whole.text.count("wanted a presence here") == 1 and "sold many games\n" not in whole.text.split("ON SCREEN")[1]
    assert "xq" not in whole.text and "[2:00]" in whole.text
    assert whole.text.index("[2:00]") < whole.text.index("Revenue 1997: 125 million")
    assert abs(whole.step - 5) < 0.01


def test_long_text_on_screen_gives_way_to_headings_and_is_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(dg, "WHOLE", 260)
    said = [(t, "speech", "plain talk about nothing much") for t in range(0, 100, 10)]
    article = [(40, "screen text", f"paragraph line {NAMES[n]} goes on and on with ordinary filler words until the margin",
                100, 200 + 30 * n, 800, 20) for n in range(12)]
    heading = [(40, "screen text", "SALES REPORT 2003", 100, 100, 400, 40),
               (40, "screen text", "about 6 hats and 13 chairs are listed for this downloadable world example",
                100, 600, 800, 20)]
    whole = dg.digest(store(tmp_path, said + article + article[:3] + heading), 100)
    assert "Sales Report 2003" in whole.text and "6 hats and 13 chairs" in whole.text
    assert "paragraph line hotel" not in whole.text and "letters)" in whole.text and whole.left_out > 500
    _, lines, _ = dg.read_backup(tmp_path)
    assert "paragraph line hotel" in dg.all_words(lines, 30, 60)                   # a closer look has all of it
    assert [round(line.t) for line in dg.where_shown(lines, "sales report")] == [40]


def test_parts_are_cut_between_time_marks():
    text = "".join(f"[{n}:00] {'word ' * 3000}\n" for n in range(8))
    parts = dg.Digest(text, 0, 0, False, 0, 4.0).parts()
    assert "".join(parts) == text and len(parts) > 2
    assert all(p.startswith("[") and len(p) <= 50_000 for p in parts)


def test_very_long_speech_loses_only_words_without_meaning():
    from changeview.digest import brief
    assert brief("Um, he was fired by the head of a studio, not an actor.") == "he was fired by head of studio, not actor."
    assert brief("Vitamin A and the A-team say uh-huh") == "Vitamin A and A-team say uh-huh"


def test_another_number_in_the_same_words_is_news_but_a_clock_is_not():
    say = lambda t, text: dg.Line(t, text, 100, 100, 30, dg.words_of(text), 400)
    totals = [say(10, "Your account total for this month is 1250"), say(40, "Your account total for this month is 1350"), say(60, "Your account total for this month is 1350")]
    assert [line.text[-4:] for line in dg.new_lines(totals)] == ["1250", "1350"]
    clock = [say(s, f"Time left in this round of play {600 - s}") for s in range(0, 600, 5)]
    assert 3 <= len(dg.new_lines(clock)) <= 30


def test_a_screen_full_of_words_that_stay_is_read_quickly():
    """23 minutes of a spreadsheet took over a minute and a half, at every closer look (found 29 December 2026)."""
    lines = [dg.Line(4.0 * look, f"cell {row} value {row * 7}", 0, row * 10, 10, ["cell", str(row), "value", str(row * 7)])
             for look in range(300) for row in range(80)]
    began = time.monotonic()
    kept = dg.new_lines(lines)
    assert time.monotonic() - began < 5 and kept == lines[:80]


def test_a_question_gets_only_the_parts_that_fit():
    text = "".join(f"[{n}:00] we talk about the weather\nON SCREEN: File / Home / Price {n} euros\n" for n in range(40))
    text = text.replace("[7:00] we talk about the weather", "[7:00] now the coupon gives ten percent")
    found = dg.passages(text, ["coupon code", "ten percent"])
    assert found == "[7:00] now the coupon gives ten percent\n[8:00] we talk about the weather\n"       # and the part right after it
    assert "Price 12 euros" in dg.passages(text, ["Price 12"]) and "File" not in dg.passages(text, ["Price 12"])
    assert dg.passages(text, ["giraffe"]) == "" == dg.passages(text, [])
    assert dg.passages(text, ["12:10"]).startswith("[12:00]") and dg.passages(text, ["12:10"]).count("[") == 2
    assert dg.passages(text, ["weather"]).count("[") == 7


def test_menus_that_are_always_there_are_left_out():
    menu = [dg.Line(float(t), "File Home Insert", 0, 0, 12, ["file", "home", "insert"]) for t in range(40)]
    news = [dg.Line(12.0, "Total 512", 0, 90, 12, ["total", "512"])]
    assert dg.without_furniture(menu + news, 40) == news
    assert dg.without_furniture(menu[:3], 3) == menu[:3]                       # a short recording has no furniture yet
