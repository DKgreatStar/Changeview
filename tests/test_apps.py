"""An app window as text: made-up control trees, no real window needed."""

import sys

import pytest

from changeview.apps import difference, read, whole
from changeview.uia import Control


def button(name, x=10, **more):
    return Control("button", name, box=(x, 0, 20, 20), **more)


def window(*children):
    return Control("window", "Test", box=(0, 0, 500, 500), children=list(children))


def files(*names):
    rows = [Control("item", n, box=(0, 100 + 20 * i, 400, 20), children=[
        Control("field", "Name", n, (0, 100 + 20 * i, 100, 20)), Control("field", "Size", f"{i + 1} KB", (100, 100 + 20 * i, 100, 20))])
        for i, n in enumerate(names)]
    return Control("list", "Items", box=(0, 100, 400, 200), children=rows)


def test_rows_keep_their_columns_and_their_place():
    text = whole(read(window(button("Back"), files("a.txt", "b.txt"))))
    assert "a.txt | 1 KB @200,110" in text and "b.txt | 2 KB @200,130" in text
    assert text.index("a.txt") < text.index("Back @20,10")                 # what the window holds comes before its buttons


def test_a_spreadsheet_becomes_rows():
    def cell(name, value, column, row):
        return Control("cell", name, value, (50 * column, 20 * row, 50, 20))
    cells = [cell("A", "", 1, 0), cell("B", "", 2, 0), cell("C", "", 3, 0)]
    cells += [cell(f"{'ABC'[c - 1]}{r}", v, c, r) for r, line in enumerate((("Crop", "Rent"), ("Kale", "70"), ("Peas", "")), 1)
              for c, v in enumerate((*line, ""), 1)]
    text = whole(read(window(Control("grid", "Grid", box=(0, 0, 400, 400), children=cells))))
    assert "Crop | Rent" in text and "Kale | 70" in text and "Peas\n" in text + "\n" and "C x=" not in text


def test_state_is_said_and_doubles_are_not():
    text = whole(read(window(button("Save", enabled=False), button("Bold", 40, ticked=1), button("Plain", 70, ticked=2),
                             Control("combobox", "Font", "Arial", (100, 0, 50, 20), children=[Control("field", "Font", "Arial", (100, 0, 40, 20))]))))
    assert "Save (greyed out)" in text and "Bold (on)" in text and "Plain @" in text and text.count("Arial") == 1


def test_hidden_things_and_passwords_are_left_out():
    text = whole(read(window(button("Ghost", hidden=True), Control("password field", "PIN", "", (0, 50, 50, 20)), button("Go"))))
    assert "Ghost" not in text and "PIN (not read)" in text


def test_later_looks_give_only_the_difference():
    before, after = read(window(*(button(f"b{i}", i * 30) for i in range(20)), files("a", "b", "c"))), read(
        window(*(button(f"b{i}", i * 30) for i in range(20)), files("a", "b", "d")))
    assert difference(before, before) == ""
    text = difference(before, after)
    assert "d | 3 KB" in text and "GONE: c | 3 KB" in text and "b1" not in text
    assert difference(before, read(window(files(*map(str, range(40)))))) is None


def test_find_gives_only_what_fits_or_everything():
    found = read(window(button("Save"), button("Print", 40)))
    assert "Print" in whole(found, ["print"]) and "Save" not in whole(found, ["print"])
    assert "Save" in whole(found, ["giraffe"]) and whole(found, ["giraffe"]).startswith("Nothing here has these words")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_can_be_listed_and_read():
    from changeview import uia
    opened = uia.windows()
    assert isinstance(opened, list)
    desktop = __import__("ctypes").windll.user32.GetDesktopWindow()
    assert uia.read_window(desktop, most=30).kind
