"""
test_inspector_layout.py — Inspector riorganizzato: testo in alto, avvisi, originale (solo
per i sottotitoli tradotti), tempi, chi parla.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QPoint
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


def _y(insp, w) -> int:
    return w.mapTo(insp, QPoint(0, 0)).y()


def test_text_comes_before_times(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao a tutti.")])
    assert _y(insp, insp.text_edit) < _y(insp, insp.start_spin) < _y(insp, insp.speaker_combos[0])
    insp.deleteLater()


def test_start_and_end_share_a_row(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao a tutti.")])
    assert _y(insp, insp.start_spin) == _y(insp, insp.end_spin)
    insp.deleteLater()


def _contains(layout, widget) -> bool:
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is widget:
            return True
        if item.layout() is not None and _contains(item.layout(), widget):
            return True
    return False


def test_original_shown_only_for_translated(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao a tutti.", source_text="Hello everyone."),
                          Subtitle(2, 4, "Scritto a mano.")])
    assert insp.source_label.isVisible()
    assert insp.source_label.text() == "Hello everyone."
    insp.show_row(1)
    QApplication.processEvents()
    assert not insp.source_label.isVisible()
    assert not insp.source_title.isVisible()
    insp.deleteLater()


def test_original_title_names_the_language(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao.", source_text="Hello.")])
    assert insp.source_title.text() == "Originale"
    insp.set_source_language("en")
    assert insp.source_title.text() == "Originale · inglese"
    insp.set_source_language("")
    assert insp.source_title.text() == "Originale"
    insp.deleteLater()


def test_original_text_can_be_selected(app):
    from PySide6.QtCore import Qt
    insp, _ = _inspector([Subtitle(0, 2, "Ciao.", source_text="Hello.")])
    assert insp.source_label.textInteractionFlags() & Qt.TextSelectableByMouse
    assert insp.source_label.wordWrap()
    insp.deleteLater()


def test_focus_chain_starts_with_text(app):
    insp, _ = _inspector([Subtitle(0, 2, "Ciao.")])
    chain = insp.focus_chain()
    assert chain[0] is insp.text_edit
    # poi le parole da correggere e Riascolta (se visibili), quindi i tempi
    i = chain.index(insp.listen_btn)
    assert chain[1:i] == insp.spelling_buttons
    assert chain[i + 1:i + 3] == [insp.start_spin, insp.end_spin]
    assert chain[-1] is insp.rename_btn
    insp.deleteLater()


def _width_report(content) -> str:
    """Larghezza minima di ogni riga e dei suoi widget: dice quale riga allarga il pannello
    (su Windows lo stile e i font sono diversi da quelli del Mac)."""
    from PySide6.QtWidgets import QApplication as _A

    def describe(item) -> str:
        w = item.widget()
        if w is not None:
            if w.isHidden():
                return ""
            name = w.accessibleName() or (w.text() if hasattr(w, "text") else "")
            return f"{type(w).__name__}({name})={w.minimumSizeHint().width()}/{w.minimumWidth()}"
        inner = item.layout()
        if inner is None:
            return ""
        parts = [d for d in (describe(inner.itemAt(j)) for j in range(inner.count())) if d]
        return f"[{item.minimumSize().width()}: " + ", ".join(parts) + "]"

    lay = content.layout()
    lines = [f"stile {_A.style().name()}, font {_A.font().family()} {_A.font().pointSizeF()}"]
    for i in range(lay.count()):
        d = describe(lay.itemAt(i))
        if d:
            lines.append(f"{lay.itemAt(i).minimumSize().width()} {d}")
    return "\n".join(lines)


def test_inspector_fits_its_usual_width(app):
    """Nessuna riga è più larga dei pulsanti "Sposta", che il pannello largo 324 px ha sempre
    contenuto: Inizio e Fine affiancati non lo allargano (con i campi larghi quanto il
    massimo era 409 px sul Mac; con le etichette di fianco 440 px sulla CI di Windows, dove
    il testo misura il doppio). Confronto fra righe: vale con qualunque font."""
    from PySide6.QtWidgets import QScrollArea
    insp, _ = _inspector([Subtitle(0, 2, "Ciao.", source_text="Hello.")])
    content = insp.findChild(QScrollArea).widget()
    lay = content.layout()
    margins = lay.contentsMargins().left() + lay.contentsMargins().right()
    shifts = next(lay.itemAt(i).layout() for i in range(lay.count())
                  if lay.itemAt(i).layout() is not None
                  and _contains(lay.itemAt(i).layout(), insp._shift_buttons[0]))
    assert content.minimumSizeHint().width() <= shifts.minimumSize().width() + margins, \
        _width_report(content)
    insp.deleteLater()
