"""
test_name_search_dialog.py — Finestra "Cerca nomi" e pulsante accanto al glossario della Home:
ricerca all'apertura, caselle non spuntate, messaggi (nessuna pagina, nessun nome, errore),
finestra chiusa durante la ricerca, pulsante grigio senza rete, nomi aggiunti dopo quelli
scritti a mano. Ricerche finte: mai la rete vera.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from core import name_search
from core.name_search import NameSearchError, PageHit
from ui import home_widget, network_status
from ui.name_search_dialog import NameSearchDialog
from ui.network_status import NetworkStatus


def _wait_until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            raise AssertionError("condizione non raggiunta")
        QApplication.processEvents()
        time.sleep(0.01)


def _online():
    return NetworkStatus(lambda: True)


def test_dialog_does_not_search_on_open(app):
    """Il titolo viene dal nome del file (può contenere nomi di persone): niente va in rete
    finché l'utente non lo vede e preme Cerca."""
    called = []
    d = NameSearchDialog("Matrimonio Giulia e Marco", "it", _online(),
                         search=lambda t, l: called.append(t) or [], names=lambda p, l: [])
    for _ in range(5):
        QApplication.processEvents()
    assert called == [] and "Cerca" in d.status_lbl.text()


def test_dialog_search_lists_unchecked_names(app):
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune (film 2021)", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    assert d.page_combo.currentText() == "Dune (film 2021)"
    assert d.chosen_names() == [] and not d.add_btn.isEnabled()
    d.names_list.item(1).setCheckState(Qt.Checked)
    assert d.chosen_names() == ["Arrakis"] and d.add_btn.isEnabled()


def test_dialog_other_page_reloads_names(app):
    asked = []

    def names(page, lang):
        asked.append(page)
        return [page.split()[0] + "Nome"]
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune (film 2021)", ""),
                                              PageHit("Dune (romanzo)", "")],
                         names=names)
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 1)
    d.page_combo.setCurrentIndex(1)
    _wait_until(lambda: asked[-1] == "Dune (romanzo)" and d.names_list.count() == 1)


def test_dialog_empty_title_does_not_search(app):
    called = []
    d = NameSearchDialog("", "it", _online(),
                         search=lambda t, l: called.append(t) or [], names=lambda p, l: [])
    for _ in range(5):
        QApplication.processEvents()
    assert called == [] and d.title_edit.text() == ""


def test_dialog_no_pages_message(app):
    d = NameSearchDialog("VID 20240501", "it", _online(),
                         search=lambda t, l: [], names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "Nessuna pagina trovata" in d.status_lbl.text())
    assert d.search_btn.isEnabled()


def test_dialog_error_message_and_retry(app):
    def boom(t, l):
        raise NameSearchError("Wikipedia non risponde. Controlla la connessione.")
    d = NameSearchDialog("Dune", "it", _online(), search=boom, names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "non risponde" in d.status_lbl.text())
    assert d.search_btn.isEnabled()


def test_dialog_no_names_message(app):
    d = NameSearchDialog("Dune", "ja", _online(),
                         search=lambda t, l: [PageHit("デューン", "")], names=lambda p, l: [])
    d.search_btn.click()
    _wait_until(lambda: "Nessun nome trovato" in d.status_lbl.text())


def test_dialog_closed_while_searching_ignores_late_result(app):
    gate = threading.Event()
    names_called = []

    def slow(t, l):
        gate.wait(5)
        return [PageHit("Dune", "")]
    d = NameSearchDialog("Dune", "it", _online(), search=slow,
                         names=lambda p, l: names_called.append(p) or ["Leto"])
    d.search_btn.click()
    d.reject()
    d.deleteLater()
    QApplication.processEvents()
    gate.set()
    _wait_until(lambda: not name_search._RUNNING)
    for _ in range(5):
        QApplication.processEvents()
    assert names_called == []


def test_return_after_ticking_adds_instead_of_searching_again(app):
    from PySide6.QtTest import QTest
    searches = []
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: searches.append(t) or [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    d.names_list.item(0).setCheckState(Qt.Checked)
    d.names_list.setFocus()
    QTest.keyClick(d.names_list, Qt.Key_Return)
    assert searches == ["Dune"]
    assert d.result() == QDialog.Accepted and d.chosen_names() == ["Paul Atreides"]


def test_return_in_title_field_searches_without_closing(app):
    from PySide6.QtTest import QTest
    searches = []
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: searches.append(t) or [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 1)
    d.names_list.item(0).setCheckState(Qt.Checked)
    d.title_edit.setFocus()
    d.title_edit.setText("Dune Messiah")
    QTest.keyClick(d.title_edit, Qt.Key_Return)
    _wait_until(lambda: searches == ["Dune", "Dune Messiah"])
    assert d.isVisible() and d.result() != QDialog.Accepted


def test_dialog_goes_offline(app):
    net = _online()
    d = NameSearchDialog("", "it", net, search=lambda t, l: [], names=lambda p, l: [])
    net.set_online(False)
    assert not d.search_btn.isEnabled()
    assert d.status_lbl.text() == "Serve internet: scrivi i nomi a mano"


def test_network_status_signal_only_on_change(app):
    net = NetworkStatus(lambda: True)
    seen = []
    net.changed.connect(seen.append)
    net.set_online(True)
    net.set_online(False)
    net.set_online(False)
    assert seen == [False] and not net.online()


def test_home_button_disabled_offline(app, monkeypatch):
    net = NetworkStatus(lambda: False)
    monkeypatch.setattr(network_status, "shared", lambda: net)
    home = home_widget.HomeWidget()
    assert not home.name_search_btn.isEnabled()
    assert home.name_search_btn.toolTip() == "Serve internet: scrivi i nomi a mano"
    net.set_online(True)
    assert home.name_search_btn.isEnabled()
    assert home.name_search_btn.toolTip() != "Serve internet: scrivi i nomi a mano"


def test_home_adds_chosen_names_after_typed_glossary(app, monkeypatch):
    monkeypatch.setattr(network_status, "shared", _online)

    class FakeDialog:
        args = None

        def __init__(self, title, lang, network, parent=None):
            FakeDialog.args = (title, lang)

        def exec(self):
            return QDialog.Accepted

        def chosen_names(self):
            return ["Usul", "rossi"]
    monkeypatch.setattr(home_widget, "NameSearchDialog", FakeDialog)
    home = home_widget.HomeWidget()
    home._source_path = "/x/Dune.Part.Two.2024.1080p.mkv"
    home.lang_combo.setCurrentIndex(home.lang_combo.findData("en"))
    home.glossary_edit.setText("Rossi, Harkonnen")
    home._open_name_search()
    assert FakeDialog.args == ("Dune Part Two", "en")
    assert home.glossary_edit.text() == "Rossi, Harkonnen, Usul"


def test_home_cancelled_dialog_leaves_glossary(app, monkeypatch):
    monkeypatch.setattr(network_status, "shared", _online)

    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return QDialog.Rejected

        def chosen_names(self):
            return ["Usul"]
    monkeypatch.setattr(home_widget, "NameSearchDialog", FakeDialog)
    home = home_widget.HomeWidget()
    home.glossary_edit.setText("Rossi")
    home._open_name_search()
    assert home.glossary_edit.text() == "Rossi"


def _listed_dialog():
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    d.show()
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    return d


def test_click_anywhere_on_the_row_ticks_the_name(app):
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    rect = d.names_list.visualItemRect(d.names_list.item(1))
    where = rect.center() + type(rect.center())(rect.width() // 4, 0)   # sul testo, a destra
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, where)
    assert d.chosen_names() == ["Arrakis"]
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, where)
    assert d.chosen_names() == []


def test_space_ticks_the_current_name(app):
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    d.names_list.setFocus()
    d.names_list.setCurrentRow(0)
    QTest.keyClick(d.names_list, Qt.Key_Space)
    assert d.chosen_names() == ["Paul Atreides"]
    QTest.keyClick(d.names_list, Qt.Key_Space)
    assert d.chosen_names() == []


def test_click_on_the_box_still_ticks_once(app):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    d = _listed_dialog()
    rect = d.names_list.visualItemRect(d.names_list.item(0))
    box = QPoint(rect.left() + 10, rect.center().y())
    QTest.mouseClick(d.names_list.viewport(), Qt.LeftButton, Qt.NoModifier, box)
    assert d.chosen_names() == ["Paul Atreides"]


def test_select_all_button(app):
    d = NameSearchDialog("Dune", "it", _online(),
                         search=lambda t, l: [PageHit("Dune", "")],
                         names=lambda p, l: ["Paul Atreides", "Arrakis"])
    assert not d.select_all_btn.isEnabled()          # niente nomi ancora
    d.search_btn.click()
    _wait_until(lambda: d.names_list.count() == 2)
    assert d.select_all_btn.isEnabled() and d.select_all_btn.text() == "Seleziona tutti"
    d.select_all_btn.click()
    assert d.chosen_names() == ["Paul Atreides", "Arrakis"]
    assert d.select_all_btn.text() == "Deseleziona tutti" and d.add_btn.isEnabled()
    d.select_all_btn.click()
    assert d.chosen_names() == [] and d.select_all_btn.text() == "Seleziona tutti"
    d.names_list.item(0).setCheckState(Qt.Checked)        # uno solo: si può ancora selezionare tutto
    assert d.select_all_btn.text() == "Seleziona tutti"
