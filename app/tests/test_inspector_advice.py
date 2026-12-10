"""
test_inspector_advice.py — Avvisi dell'Inspector spiegati con i numeri, parole da correggere
come pulsanti, "Riascolta" per le parole incerte.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication

from core import spelling
from core.subtitle_model import Subtitle
from core import subtitle_table_model as stm
from core.subtitle_table_model import SubtitleTableModel


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def no_user_words(monkeypatch):
    monkeypatch.setattr(spelling.SPELLER, "_user", set())
    spelling.SPELLER._cache.clear()
    yield
    spelling.SPELLER._cache.clear()


def _inspector(subs):
    from ui.inspector_widget import InspectorWidget
    model = SubtitleTableModel(list(subs))
    insp = InspectorWidget()
    insp.bind_model(model)
    insp.resize(340, 900)
    insp.show()
    insp.show_row(0)
    QApplication.processEvents()
    return insp, model


# ── Avvisi spiegati ──────────────────────────────────────────────────────────

def _advice(sub, next_start=None):
    from core.transcription_config import active_readability
    from ui.inspector_widget import reading_advice
    model = SubtitleTableModel([sub] + ([Subtitle(next_start, next_start + 2, "Dopo.")]
                                        if next_start is not None else []))
    return reading_advice(sub, model.row_review(0), active_readability(), next_start)


def test_reading_advice_for_too_fast():
    sub = Subtitle(0, 1, "Ventisei caratteri qui oh!")             # 26 caratteri in 1 s
    assert len(sub.text) == 26
    assert _advice(sub) == [(
        "Troppo veloce: 26,0 caratteri al secondo (massimo 20). "
        "Allunga di 0,30 s o togli 6 caratteri.", "err")]


def test_reading_advice_for_fast_but_allowed():
    text = "Questa frase è lunga trentasei car"                      # 34 caratteri
    sub = Subtitle(0, 1.9, text, asr_text=text)                     # 17,9 car/s
    (line, token), = _advice(sub)
    assert token == "warn"
    assert line.startswith("Veloce: 17,9 caratteri al secondo (consigliato 17).")
    assert "Allunga di 0,10 s o togli 2 caratteri." in line


def test_reading_advice_for_too_short_and_overlap():
    sub = Subtitle(0, 0.45, "Sì.")
    assert ("Troppo breve: dura 0,45 s, almeno 0,833 s. Allunga di 0,39 s.", "warn") \
        in _advice(sub)
    sub = Subtitle(0, 2.12, "Abbastanza lungo.")
    assert _advice(sub, next_start=2.0) == [
        ("Sovrapposto: finisce 0,12 s dopo l'inizio del successivo.", "err")]


def test_reading_advice_for_empty():
    assert _advice(Subtitle(0, 2, "")) == [
        ("Vuoto: scrivi il testo o elimina il sottotitolo.", "err")]


def test_no_warnings_says_so(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao a tutti.", asr_text="Ciao a tutti.")])
    assert insp.issues_label.isVisible()
    assert insp.issues_label.text() == "Nessun problema rilevato"
    insp.deleteLater()


def test_spelling_word_button_offers_fixes(app):
    insp, _ = _inspector([Subtitle(0, 2, "il cittadinno vota")])
    assert [b.text() for b in insp.spelling_buttons] == ["cittadinno"]
    menu = insp._word_menu("cittadinno")
    texts = [a.text() for a in menu.actions()]
    assert "cittadino" in texts
    assert "Aggiungi «cittadinno» al dizionario" in texts
    edits = []
    insp.text_committed.connect(lambda row, text: edits.append(text))
    next(a for a in menu.actions() if a.text() == "cittadino").trigger()
    assert edits == ["il cittadino vota"]
    insp.deleteLater()


def test_listen_button_only_for_uncertain_words(app):
    insp, _ = _inspector([Subtitle(0, 2, "così colorato", asr_text="così colorato",
                                   uncertain=("colorato",)),
                          Subtitle(2, 4, "Tutto chiaro.", asr_text="Tutto chiaro.")])
    assert insp.listen_btn.isVisible()
    rows = []
    insp.listen_requested.connect(rows.append)
    insp.listen_btn.click()
    assert rows == [0]
    insp.show_row(1)
    QApplication.processEvents()
    assert not insp.listen_btn.isVisible()
    insp.deleteLater()


class _FakePlayer:
    def __init__(self):
        self.calls = []

    def seek(self, ms):
        self.calls.append(("seek", ms))

    def play(self):
        self.calls.append(("play",))


def test_listen_seeks_and_plays(app):
    from ui.subtitle_timeline import SubtitleTimeline
    tl = SubtitleTimeline()
    tl.load_subtitles([Subtitle(0, 2, "a"), Subtitle(3.25, 5, "così colorato",
                                                     asr_text="così colorato",
                                                     uncertain=("colorato",))])
    tl.player = _FakePlayer()
    tl.inspector.listen_requested.emit(1)
    assert tl.player.calls == [("seek", 3250), ("play",)]
    tl.deleteLater()


def test_listen_without_player_does_nothing(app):
    from ui.subtitle_timeline import SubtitleTimeline
    tl = SubtitleTimeline()
    tl.load_subtitles([Subtitle(0, 2, "a")])
    tl.inspector.listen_requested.emit(0)          # nessun player: nessun errore
    tl.inspector.listen_requested.emit(7)          # riga che non c'è
    tl.deleteLater()


# ── Revisione finale ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("sub", [
    Subtitle(0, 0.45, "Sì."),                                         # troppo breve
    Subtitle(0, 0.701, "Ok."),
    Subtitle(0, 2.0, "Quaranta caratteri esatti in questa riga."[:40]),  # veloce
    Subtitle(0, 1.0, "Ventisei caratteri qui oh!"),                   # troppo veloce
])
def test_following_the_advice_clears_the_warning(sub):
    import re
    from dataclasses import replace
    (line, _), = _advice(sub)
    longer = float(re.search(r"Allunga di (\d+,\d+) s", line).group(1).replace(",", "."))
    fixed = replace(sub, end=sub.end + longer)
    codes = SubtitleTableModel([fixed]).row_review(0).codes
    if line.startswith("Troppo veloce"):
        # il consiglio porta al massimo: resta al più "veloce" (sopra l'obiettivo)
        assert codes in ((), (stm.ISSUE_FAST,))
    else:
        assert codes == ()


def test_counts_follow_the_dictionary_and_the_limits(app):
    from core.transcription_config import (
        ReadabilityLimits, active_readability, set_active_readability)
    from ui.subtitle_timeline import SubtitleTimeline
    tl = SubtitleTimeline()
    tl.load_subtitles([Subtitle(0, 2, "il cittadinno"),                 # 6,5 car/s
                       Subtitle(3, 5, "Una riga normale.", asr_text="Una riga normale.")])
    assert tl.issue_bar.btn_spelling.text() == "Ortografia 1"
    spelling.SPELLER.add_user_word("cittadinno")
    QApplication.processEvents()
    assert tl.issue_bar.btn_spelling.text() == "Ortografia 0"
    old = active_readability()
    try:
        set_active_readability(ReadabilityLimits(warn_cps=6.0))   # 6,5 e 8,5 car/s
        tl.model.refresh_checks()
        QApplication.processEvents()
        assert tl.issue_bar.btn_reading.text() == "Lettura 2"
    finally:
        set_active_readability(old)
    tl.deleteLater()


def test_word_button_works_while_typing(app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QTextCursor
    from PySide6.QtTest import QTest
    from ui.workspace import WorkspaceWidget
    ws = WorkspaceWidget()                 # Inspector e tabella nella stessa finestra
    tl = ws.timeline
    ws.resize(1400, 900)
    ws.show()
    tl.load_subtitles([Subtitle(0, 3, "il cittadinno vota")])
    QApplication.processEvents()
    insp = tl.inspector
    opened = []
    insp._show_word_menu = lambda word, button: opened.append(word)
    ws.activateWindow()
    QTest.qWaitForWindowActive(ws)
    insp.text_edit.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is insp.text_edit
    insp.text_edit.moveCursor(QTextCursor.End)
    QTest.keyClicks(insp.text_edit, " oggi")            # testo non ancora applicato
    QApplication.processEvents()
    btn = insp.spelling_buttons[0]
    QTest.mousePress(btn, Qt.LeftButton)
    QApplication.processEvents()            # come fra pressione e rilascio veri
    assert btn in insp.spelling_buttons, "il pulsante premuto è stato ricreato"
    QTest.mouseRelease(btn, Qt.LeftButton)
    QApplication.processEvents()
    assert opened == ["cittadinno"]
    ws.deleteLater()


def test_selected_row_stays_on_screen_after_a_filter_change(app):
    from core.subtitle_table_model import FAMILY_SPELLING
    from ui.subtitle_timeline import SubtitleTimeline
    tl = SubtitleTimeline()
    tl.resize(900, 500)
    tl.show()
    subs = [Subtitle(i * 3, i * 3 + 2, "il cittadinno" if i % 3 == 0 else "Riga a posto.",
                     asr_text="" if i % 3 == 0 else "Riga a posto.") for i in range(300)]
    tl.load_subtitles(subs)
    QApplication.processEvents()
    tl.set_issue_filter(FAMILY_SPELLING)
    tl.view.selectRow(201)
    tl.view.scrollTo(tl.model.index(201, 0))
    QApplication.processEvents()
    tl.set_issue_filter("")
    QApplication.processEvents()
    rect = tl.view.visualRect(tl.model.index(201, 0))
    assert tl.view.viewport().rect().intersects(rect)
    tl.deleteLater()


def _tab_walk_from(widget, stop):
    """Widget raggiunti con Tab da ``widget`` fino a ``stop`` (escluso)."""
    from PySide6.QtCore import Qt
    seen, w = [], widget.nextInFocusChain()
    while w is not stop and w is not widget:
        if (w.focusPolicy() & Qt.TabFocus) and w.isVisible() and w.isEnabled():
            seen.append(w)
        w = w.nextInFocusChain()
    return seen


def test_word_buttons_come_right_after_the_text_with_tab(app):
    insp, _ = _inspector([Subtitle(0, 2, "il cittadinno vota")])
    assert _tab_walk_from(insp.text_edit, insp.start_spin) == insp.spelling_buttons
    insp.deleteLater()


def test_listen_button_comes_right_after_the_text_with_tab(app):
    insp, _ = _inspector([Subtitle(0, 2, "così colorato", asr_text="così colorato",
                                   uncertain=("colorato",))])
    assert _tab_walk_from(insp.text_edit, insp.start_spin) == [insp.listen_btn]
    insp.deleteLater()


def test_word_buttons_follow_what_is_being_typed(app):
    insp, _ = _inspector([Subtitle(0, 2, "il cittadinno vota")])
    insp.text_edit.setPlainText("il cittadino vota")      # corretto, non ancora applicato
    QApplication.processEvents()
    assert insp.spelling_buttons == []
    assert insp.issues_label.isVisible()
    insp.text_edit.setPlainText("il cittadino votta")
    QApplication.processEvents()
    assert [b.text() for b in insp.spelling_buttons] == ["votta"]
    insp.deleteLater()
