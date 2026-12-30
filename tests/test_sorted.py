"""The sorted text of a finished recording is kept, and gives the same answers."""

import sqlite3

import pytest

from changeview import digest as dg
from test_digest import store

SAID = [(t, "speech", f"now we open part {t} of the settings") for t in range(0, 200, 10)]
SHOWN = [(t, "screen text", f"Invoice total {t * 7} euros for customer Bakker") for t in range(0, 200, 5)]


@pytest.fixture
def folder(tmp_path):
    return store(tmp_path, SAID + SHOWN)


def test_the_kept_text_gives_the_same_answer_as_sorting_again(folder):
    plain = dg.digest(folder, 200)
    first, second = dg.sorted_backup(folder, True), dg.sorted_backup(folder, True)
    assert (folder / "backup" / "sorted.json").exists() and first == second
    assert first[:3] == dg.read_backup(folder)
    assert dg.digest(folder, 200, backup=first) == dg.digest(folder, 200, backup=second) == plain
    assert dg.digest(folder, 200, backup=second) == plain                     # and using it does not change it


def test_an_unfinished_recording_is_not_kept(folder):
    dg.sorted_backup(folder)
    assert not (folder / "backup" / "sorted.json").exists()


@pytest.mark.parametrize("damage", ["", "{}", "[]", '{"stamp": 3}', "null"])
def test_a_damaged_file_is_made_again(folder, damage):
    right = dg.sorted_backup(folder, True)
    (folder / "backup" / "sorted.json").write_text(damage, encoding="utf-8")
    assert dg.sorted_backup(folder, True) == right


def test_a_changed_recording_is_sorted_again(folder):
    before = dg.sorted_backup(folder, True)
    db = sqlite3.connect(folder / "backup" / "index.db")
    db.execute("INSERT INTO entries (t, kind, text, x, y, w, h) SELECT 199, kind, 'Warranty until Saturday', x, y, w, h FROM entries WHERE kind = 'screen text' LIMIT 1")
    db.commit()
    db.close()
    after = dg.sorted_backup(folder, True)
    assert len(after[1]) == len(before[1]) + 1 and "Warranty" in dg.digest(folder, 200, backup=after).text
