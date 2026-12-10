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
    assert ("Troppo breve: dura 0,45 s, almeno 0,83 s. Allunga di 0,38 s.", "warn") \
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
