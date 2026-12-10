"""
test_issue_filter.py — Barra dei filtri sopra la tabella: conteggi per tipo di avviso,
righe di un tipo solo, ‹ › per passare da un problema all'altro.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication

from core import spelling
from core.subtitle_model import Subtitle
from core.subtitle_table_model import FAMILY_LISTEN, FAMILY_READING, FAMILY_SPELLING


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def no_user_words(monkeypatch):
    monkeypatch.setattr(spelling.SPELLER, "_user", set())
    spelling.SPELLER._cache.clear()
    yield
    spelling.SPELLER._cache.clear()


def _subs():
    return [
        Subtitle(0, 3, "Tutto bene qui.", asr_text="Tutto bene qui."),            # 0 a posto
        Subtitle(3, 3.5, "Questa riga è davvero troppo lunga per mezzo secondo.",
                 asr_text="Questa riga è davvero troppo lunga per mezzo secondo."),  # 1 lettura
        Subtitle(4, 7, "il cittadinno", asr_text=""),                              # 2 ortografia
        Subtitle(7, 10, "così colorato", asr_text="così colorato",
                 uncertain=("colorato",)),                                         # 3 riascolto
        Subtitle(10, 10.4, "Ops.", asr_text="Ops."),                               # 4 lettura
    ]


@pytest.fixture
def timeline(app):
    from ui.subtitle_timeline import SubtitleTimeline
    tl = SubtitleTimeline()
    tl.resize(900, 500)
    tl.show()
    tl.load_subtitles(_subs())
    QApplication.processEvents()
    yield tl
    tl.deleteLater()


def _texts(bar):
    return [b.text() for b in (bar.btn_all, bar.btn_reading, bar.btn_spelling, bar.btn_listen)]


def test_counts_follow_the_model(timeline):
    bar = timeline.issue_bar
    assert _texts(bar) == ["Tutti 5", "Lettura 2", "Ortografia 1", "Da riascoltare 1"]
    timeline.inspector.text_committed.emit(2, "il cittadino")       # refuso corretto
    QApplication.processEvents()
    assert bar.btn_spelling.text() == "Ortografia 0"
    assert not bar.btn_spelling.isEnabled()
    timeline.undo_stack.undo()
    QApplication.processEvents()
    assert bar.btn_spelling.text() == "Ortografia 1"


def test_filter_hides_other_rows(timeline):
    timeline.set_issue_filter(FAMILY_READING)
    view = timeline.view
    assert [r for r in range(5) if not view.isRowHidden(r)] == [1, 4]
    timeline.set_issue_filter("")
    assert not any(view.isRowHidden(r) for r in range(5))


def test_clicking_the_active_filter_again_shows_all(timeline):
    bar = timeline.issue_bar
    bar.btn_listen.click()
    assert timeline.view.isRowHidden(0)
    bar.btn_listen.click()
    assert bar.btn_all.isChecked()
    assert not timeline.view.isRowHidden(0)


def test_selected_row_stays_visible_after_its_fix(timeline):
    timeline.set_issue_filter(FAMILY_READING)
    timeline.view.selectRow(1)
    timeline.inspector.text_committed.emit(1, "Corta.")               # non è più veloce
    QApplication.processEvents()
    assert not timeline.view.isRowHidden(1)
    timeline.set_issue_filter(FAMILY_SPELLING)
    assert timeline.view.isRowHidden(1)


def test_step_moves_between_problem_rows(timeline):
    timeline.view.selectRow(0)
    timeline.step_issue(+1)
    assert timeline._current_row() == 1
    timeline.step_issue(+1)
    assert timeline._current_row() == 2            # "Tutti": qualunque avviso
    timeline.set_issue_filter(FAMILY_READING)
    timeline.view.selectRow(1)
    timeline.step_issue(+1)
    assert timeline._current_row() == 4
    timeline.step_issue(+1)
    assert timeline._current_row() == 4            # l'ultimo: resta lì
    timeline.step_issue(-1)
    assert timeline._current_row() == 1


def test_step_from_the_bar_buttons(timeline):
    timeline.view.selectRow(0)
    timeline.issue_bar.btn_next.click()
    assert timeline._current_row() == 1
    timeline.issue_bar.btn_prev.click()
    assert timeline._current_row() == 1            # prima della 1 non ci sono problemi


def test_reload_resets_the_filter(timeline):
    timeline.set_issue_filter(FAMILY_LISTEN)
    timeline.load_subtitles(_subs())
    QApplication.processEvents()
    assert timeline.issue_bar.btn_all.isChecked()
    assert not any(timeline.view.isRowHidden(r) for r in range(5))


def test_filter_bar_is_in_the_tab_order_before_the_table(timeline):
    chain = timeline.focus_chain()
    bar = timeline.issue_bar
    i_view = chain.index(timeline.view)
    for btn in (bar.btn_all, bar.btn_reading, bar.btn_spelling, bar.btn_listen,
                bar.btn_prev, bar.btn_next):
        assert chain.index(btn) < i_view


# ── Con un filtro attivo la selezione resta fra le righe filtrate ────────────

def test_delete_under_a_filter_selects_the_next_filtered_row(timeline):
    timeline.set_issue_filter(FAMILY_READING)              # righe 1 e 4
    timeline.view.selectRow(1)
    timeline._delete_selected()
    QApplication.processEvents()
    # rimaste: 0 a posto, 1 ortografia, 2 riascolto, 3 lettura (era la 4)
    assert timeline._current_row() == 3
    assert [r for r in range(4) if not timeline.view.isRowHidden(r)] == [3]


def test_shift_arrows_skip_hidden_rows(timeline):
    timeline.set_issue_filter(FAMILY_READING)
    timeline.view.selectRow(1)
    timeline._go_next_sub()
    assert timeline._current_row() == 4
    timeline._go_prev_sub()
    assert timeline._current_row() == 1


def test_playback_does_not_select_hidden_rows(timeline):
    timeline.set_issue_filter(FAMILY_READING)
    timeline.view.selectRow(1)
    timeline.view.setFocus()
    timeline._on_player_pos(8000)                          # riga 3, nascosta
    assert timeline._current_row() == 1
    assert timeline.view.isRowHidden(3)
    timeline._on_player_pos(10200)                         # riga 4, nel filtro
    assert timeline._current_row() == 4


def test_steps_follow_the_active_filter_count(app):
    from ui.issue_filter_bar import IssueFilterBar
    bar = IssueFilterBar()
    bar.set_counts(5, {FAMILY_READING: 2, FAMILY_SPELLING: 0, FAMILY_LISTEN: 1})
    assert bar.btn_next.isEnabled()
    bar.set_filter(FAMILY_SPELLING)
    assert not bar.btn_next.isEnabled() and not bar.btn_prev.isEnabled()
    bar.set_filter(FAMILY_LISTEN)
    assert bar.btn_next.isEnabled()
    bar.deleteLater()


def test_last_problem_of_the_filter_fixed_goes_back_to_all(timeline):
    timeline.set_issue_filter(FAMILY_SPELLING)             # solo la riga 2
    timeline.view.selectRow(2)
    timeline.inspector.text_committed.emit(2, "il cittadino")
    QApplication.processEvents()
    assert timeline.issue_bar.btn_all.isChecked()
    assert not any(timeline.view.isRowHidden(r) for r in range(5))
    assert timeline._current_row() == 2
