"""
test_review_families.py — Le tre famiglie di avvisi dell'editor (core.subtitle_table_model):
lettura (tempi e velocità), ortografia, parole da riascoltare.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication

from core import spelling
from core import subtitle_table_model as stm
from core.subtitle_model import Subtitle


@pytest.fixture(scope="module", autouse=True)
def _app():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def no_user_words(monkeypatch):
    monkeypatch.setattr(spelling.SPELLER, "_user", set())
    spelling.SPELLER._cache.clear()
    yield
    spelling.SPELLER._cache.clear()


def _model(*subs):
    return stm.SubtitleTableModel(list(subs))


def test_row_review_splits_the_three_families():
    fast_typo = Subtitle(0, 0.5, "il cittadinno arriva adesso")        # 27 car. in 0,5 s
    listen = Subtitle(1, 4, "così colorato", asr_text="così colorato",
                      uncertain=("colorato",))
    m = _model(fast_typo, listen)
    r = m.row_review(0)
    assert r.reading == "err"
    assert stm.ISSUE_TOO_FAST in r.codes
    assert r.misspelled == ("cittadinno",)
    assert r.families == (stm.FAMILY_READING, stm.FAMILY_SPELLING)
    r = m.row_review(1)
    assert r.uncertain == ("colorato",)
    assert r.families == (stm.FAMILY_LISTEN,)


def test_fast_but_under_the_maximum_is_a_warning():
    # 18 caratteri al secondo: oltre l'obiettivo (17), sotto il massimo (20)
    text = "Questa frase è lunga trentasei car"
    m = _model(Subtitle(0, len(text) / 18, text, asr_text=text))
    r = m.row_review(0)
    assert r.reading == "warn"
    assert stm.ISSUE_FAST in r.codes
    assert r.families == (stm.FAMILY_READING,)


def test_clean_row_has_no_family():
    m = _model(Subtitle(0, 3, "Tutto bene qui.", asr_text="Tutto bene qui."))
    r = m.row_review(0)
    assert r.families == () and r.reading is None and r.codes == ()


def test_family_rows_lists_rows_per_family():
    m = _model(Subtitle(0, 3, "Tutto bene."), Subtitle(3, 6, "il cittadinno"),
               Subtitle(6, 6.2, "Breve."))
    assert m.family_rows(stm.FAMILY_SPELLING) == [1]
    assert m.family_rows(stm.FAMILY_READING) == [2]
    assert m.family_rows(stm.FAMILY_LISTEN) == []


def test_out_of_range_row_is_clean():
    assert _model().row_review(5).families == ()


def test_italian_language_names_live_in_core():
    from core.translation import ITALIAN_LANGUAGE_NAMES
    assert ITALIAN_LANGUAGE_NAMES["en"] == "inglese"
    assert ITALIAN_LANGUAGE_NAMES["it"] == "italiano"
